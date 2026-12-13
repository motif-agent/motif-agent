"""Set the version of motif-agent where it is written, and check that no pack is a distribution."""

import argparse
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from workspace import ROOT, pack_projects

PACK_PREFIX = "motif-pack-"
VERSION = re.compile(r"^\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?$")
VERSION_LINE = re.compile(r'^version = "[^"]*"$', re.MULTILINE)
REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9._-]+)")
PIN = re.compile(r"(motif-agent(?:\[[A-Za-z0-9,_-]+\])?==)([0-9][0-9A-Za-z.]*[0-9])")
TAG = re.compile(r"(\bv)([0-9]+\.[0-9]+\.[0-9]+)\b")
PINNED = ("README*.md", "docs/**/*.md", "guide/content/**/*.html", "guide/site/*.html")
TAGGED = ("guide/site/home.html", "guide/generator/build.py")


def rewritten(text: str, version: str) -> str:
    """Replace the project version."""
    if VERSION_LINE.search(text) is None:
        raise ValueError(f"scripts/set_version.py: pyproject: has no version line to set {version}")
    return VERSION_LINE.sub(f'version = "{version}"', text, count=1)


def written(root: Path) -> Iterator[tuple[Path, re.Pattern[str]]]:
    """Each file that states the version, with the pattern that finds it there."""
    for pattern in PINNED:
        for path in sorted(root.glob(pattern)):
            yield path, PIN
    for name in TAGGED:
        if (root / name).exists():
            yield root / name, TAG


def restated(root: Path, version: str) -> list[Path]:
    changed: list[Path] = []
    for path, pattern in written(root):
        text = path.read_text(encoding="utf-8")
        new = pattern.sub(lambda match: match.group(1) + version, text)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append(path)
    return list(dict.fromkeys(changed))


def stale(root: Path, version: str) -> Iterator[str]:
    for path, pattern in written(root):
        text = path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            if match.group(2) != version:
                line = text.count("\n", 0, match.start()) + 1
                where = path.relative_to(root).as_posix()
                yield f"{where}:{line}: states {match.group(0)!r}; the version is {version}"


def requirements(loaded: dict[str, Any]) -> Iterator[str]:
    project = loaded["project"]
    yield from project.get("dependencies", ())
    for listed in project.get("optional-dependencies", {}).values():
        yield from listed
    for listed in loaded.get("dependency-groups", {}).values():
        yield from (item for item in listed if isinstance(item, str))


def version_problems(root: Path = ROOT) -> list[str]:
    """A release version, stated alike everywhere; nothing requires a pack; no pack is a project."""
    loaded = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = str(loaded["project"]["version"])
    found: list[str] = []
    if not VERSION.fullmatch(version):
        found.append(f"pyproject.toml: version {version!r} is not a release version")
    found += stale(root, version)
    for requirement in requirements(loaded):
        named = REQUIREMENT.match(requirement)
        if named is not None and named.group(1).lower().startswith(PACK_PREFIX):
            found.append(
                f"pyproject.toml: {requirement!r}: packs ship inside motif-agent, "
                "so nothing requires a motif-pack-* distribution"
            )
    for project in pack_projects(root):
        path = project.directory / "pyproject.toml"
        if "project" in tomllib.loads(path.read_text(encoding="utf-8")):
            where = path.relative_to(root).as_posix()
            found.append(f"{where}: has a [project] table; a pack is not a distribution")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="set the version of motif-agent")
    parser.add_argument("version", nargs="?", help="the new version; omit to only check")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--no-lock", action="store_true", help="do not run uv lock afterwards")
    options = parser.parse_args(argv)
    if options.version is not None:
        if not VERSION.fullmatch(options.version):
            print(f"FAIL {options.version!r} is not a release version", file=sys.stderr)
            return 1
        path = options.root / "pyproject.toml"
        path.write_text(rewritten(path.read_text(encoding="utf-8"), options.version), "utf-8")
        print(f"set pyproject.toml to {options.version}")
        for changed in restated(options.root, options.version):
            print(f"set {changed.relative_to(options.root).as_posix()} to {options.version}")
        if not options.no_lock:
            subprocess.run(["uv", "lock"], cwd=options.root, check=True)
    failures = version_problems(options.root)
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if not failures:
        print("ok  one release version everywhere it is stated, and no pack is a distribution")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
