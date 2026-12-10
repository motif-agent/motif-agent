"""Link shared pack code into the packs that declare it, and check the links (see CONTRIBUTING)."""

import argparse
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

from workspace import ROOT, PackProject, link_shared, pack_projects, shared_links


def declared(project: PackProject) -> bool:
    data = tomllib.loads((project.directory / "pyproject.toml").read_text(encoding="utf-8"))
    return data.get("tool", {}).get("motif", {}).get("shared") is True


def problems(project: PackProject, root: Path) -> Iterator[str]:
    wanted = declared(project)
    for link, target in shared_links(project, root).items():
        where, folder = link.relative_to(root).as_posix(), target.relative_to(root).as_posix()
        if not wanted:
            if link.exists() or link.is_symlink():
                yield f"{where}: exists but the pack does not set [tool.motif] shared"
        elif not link.is_symlink():
            yield f"{where}: must be a link to {folder}; run --link"
        elif link.resolve() != target.resolve():
            yield f"{where}: links to {link.readlink()}, not {folder}"


def link(project: PackProject, root: Path) -> None:
    if declared(project):
        link_shared(project, root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="create or repair the links")
    options = parser.parse_args()
    projects = pack_projects(ROOT)
    if options.link:
        for project in projects:
            link(project, ROOT)
    found = [problem for project in projects for problem in problems(project, ROOT)]
    for problem in found:
        print(f"FAIL {problem}", file=sys.stderr)
    if not found:
        users = sorted(project.name for project in projects if declared(project))
        print(f"ok  packs/_shared is linked, not copied, into {', '.join(users)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
