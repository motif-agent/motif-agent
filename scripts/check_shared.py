"""Link shared pack code into the packs that declare it, and check the links (see CONTRIBUTING)."""

import argparse
import os
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

from workspace import ROOT, PackProject, pack_projects

SHARED = ROOT / "packs" / "_shared"


def declared(project: PackProject) -> bool:
    data = tomllib.loads((project.directory / "pyproject.toml").read_text(encoding="utf-8"))
    return data.get("tool", {}).get("motif", {}).get("shared") is True


def expected_links(project: PackProject) -> dict[Path, Path]:
    return {project.source / "_shared": SHARED / "code", project.tests / "shared": SHARED / "tests"}


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def problems(project: PackProject) -> Iterator[str]:
    wanted = declared(project)
    for link, target in expected_links(project).items():
        if not wanted:
            if link.exists() or link.is_symlink():
                yield f"{relative(link)}: exists but the pack does not set [tool.motif] shared"
        elif not link.is_symlink():
            yield f"{relative(link)}: must be a link to {relative(target)}; run --link"
        elif link.resolve() != target.resolve():
            yield f"{relative(link)}: links to {link.readlink()}, not {relative(target)}"


def link(project: PackProject) -> None:
    if not declared(project):
        return
    for path, target in expected_links(project).items():
        if path.is_symlink():
            path.unlink()
        elif path.exists():
            continue
        path.symlink_to(os.path.relpath(target, path.parent), target_is_directory=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="create or repair the links")
    options = parser.parse_args()
    projects = pack_projects(ROOT)
    if options.link:
        for project in projects:
            link(project)
    found = [problem for project in projects for problem in problems(project)]
    for problem in found:
        print(f"FAIL {problem}", file=sys.stderr)
    if not found:
        users = sorted(project.name for project in projects if declared(project))
        print(f"ok  packs/_shared is linked, not copied, into {', '.join(users)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
