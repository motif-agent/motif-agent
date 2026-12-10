"""Set one version for the core and every pack, and check that versions and pins agree."""

import argparse
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from workspace import ROOT, pack_projects

CORE = "motif-agent"
PACK_PREFIX = "motif-pack-"
VERSION = re.compile(r"^\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?$")
VERSION_LINE = re.compile(r'^version = "[^"]*"$', re.MULTILINE)
PIN = re.compile(rf'"((?:{CORE}|{PACK_PREFIX}[a-z0-9]+)(?:\[[a-z0-9,-]+\])?)==[^";]*"')
REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*(?:\[[^\]]*\])?\s*(.*)$")


def pyprojects(root: Path = ROOT) -> tuple[Path, ...]:
    """The core pyproject first, then each pack's, in path order."""
    packs = (project.directory / "pyproject.toml" for project in pack_projects(root))
    return (root / "pyproject.toml", *packs)


def rewritten(text: str, version: str) -> str:
    """Replace the project version and every exact pin on the core or a pack."""
    if VERSION_LINE.search(text) is None:
        raise ValueError(f"scripts/set_version.py: pyproject: has no version line to set {version}")
    text = VERSION_LINE.sub(f'version = "{version}"', text, count=1)
    return PIN.sub(lambda found: f'"{found.group(1)}=={version}"', text)


def ours(name: str) -> bool:
    return name == CORE or name.startswith(PACK_PREFIX)


def requirements(project: dict[str, Any]) -> Iterator[str]:
    yield from project.get("dependencies", ())
    for listed in project.get("optional-dependencies", {}).values():
        yield from listed


def pin_problems(where: str, project: dict[str, Any], version: str) -> Iterator[str]:
    for requirement in requirements(project):
        found = REQUIREMENT.match(requirement)
        if found is None or not ours(found.group(1).lower()):
            continue
        if found.group(2).replace(" ", "") != f"=={version}":
            yield f"{where}: {requirement!r} must pin =={version}"


def names_of(listed: Iterable[str]) -> set[str]:
    return {found.group(1).lower() for item in listed if (found := REQUIREMENT.match(item))}


def version_problems(root: Path = ROOT) -> list[str]:
    """Every pyproject has the core version; packs pin the core; core extras pin packs."""
    paths = pyprojects(root)
    loaded = {path: tomllib.loads(path.read_text(encoding="utf-8"))["project"] for path in paths}
    version = str(loaded[paths[0]]["version"])
    found: list[str] = []
    if not VERSION.fullmatch(version):
        found.append(f"pyproject.toml: version {version!r} is not a release version")
    for path, project in loaded.items():
        where = path.relative_to(root).as_posix()
        if str(project["version"]) != version:
            found.append(f"{where}: version {project['version']} differs from the core {version}")
        found += pin_problems(where, project, version)
        if path != paths[0] and CORE not in names_of(project.get("dependencies", ())):
            found.append(f"{where}: must depend on {CORE}=={version}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="set the version of the core and every pack")
    parser.add_argument("version", nargs="?", help="the new version; omit to only check")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--no-lock", action="store_true", help="do not run uv lock afterwards")
    options = parser.parse_args(argv)
    if options.version is not None:
        if not VERSION.fullmatch(options.version):
            print(f"FAIL {options.version!r} is not a release version", file=sys.stderr)
            return 1
        for path in pyprojects(options.root):
            path.write_text(rewritten(path.read_text(encoding="utf-8"), options.version), "utf-8")
            print(f"set {path.relative_to(options.root).as_posix()} to {options.version}")
        if not options.no_lock:
            subprocess.run(["uv", "lock"], cwd=options.root, check=True)
    failures = version_problems(options.root)
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if not failures:
        print(f"ok  {len(pyprojects(options.root))} pyprojects share one version and exact pins")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
