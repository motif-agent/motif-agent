"""Test one pack in a fresh venv that holds only the core, that pack and the test tools."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from workspace import PackProject, pack_projects

ROOT = Path(__file__).resolve().parents[1]
TEST_TOOLS = re.compile(r"^(?:pytest(?:-asyncio|-cov)?|hypothesis)(?![A-Za-z0-9_-])")

ISOLATION = """
import importlib.util, json, sys
from motif.agent.app.pack import find_packs
import motif.packs
others = [
    name for name in sys.argv[2:]
    if name != sys.argv[1] and importlib.util.find_spec(f"motif.packs.{name}") is not None
]
print(json.dumps({"packs": sorted(pack.name for pack in find_packs()), "others": others}))
"""


def test_tools(root: Path = ROOT) -> list[str]:
    """The pytest requirements of the root dev group, so versions stay in one place."""
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return [item for item in project["dependency-groups"]["dev"] if TEST_TOOLS.match(item)]


def find(name: str, root: Path = ROOT) -> PackProject:
    for project in pack_projects(root):
        if project.name == name:
            return project
    known = ", ".join(project.name for project in pack_projects(root))
    raise SystemExit(f"scripts/test_pack.py: pack: no pack {name!r}; choose one of {known}")


def run(command: list[str], cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def isolated(interpreter: Path, name: str, root: Path) -> None:
    names = [project.name for project in pack_projects(root)]
    command = [str(interpreter), "-I", "-c", ISOLATION, name, *names]
    found = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
    if found != {"packs": [name], "others": []}:
        raise SystemExit(f"scripts/test_pack.py: {name}: the venv is not isolated: {found}")
    print(f"ok  the venv holds the core and only the pack {name}")


def test(name: str, python: str, root: Path = ROOT) -> None:
    project = find(name, root)
    with tempfile.TemporaryDirectory() as workdir:
        environment = Path(workdir) / "venv"
        run(["uv", "venv", "--quiet", "--python", python, str(environment)])
        interpreter = environment / "bin" / "python"
        install = ["uv", "pip", "install", "--quiet", "--python", str(interpreter), "--no-sources"]
        run([*install, str(root), str(project.directory), *test_tools(root)])
        isolated(interpreter, name, root)
        coverage = [f"--cov=motif.packs.{name}", "--cov-branch", "--cov-fail-under=100"]
        options = ["-q", "-p", "no:cacheprovider", "--cov-report=term-missing:skip-covered"]
        environment_variables = {**os.environ, "COVERAGE_FILE": str(Path(workdir) / ".coverage")}
        subprocess.run(
            [str(environment / "bin" / "pytest"), *options, *coverage, "tests"],
            cwd=project.directory,
            env=environment_variables,
            check=True,
        )
    print(f"ok  pack {name}: its tests pass with only the core installed, coverage 100%")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", nargs="*", help="pack names; default every pack")
    parser.add_argument("--list", action="store_true", help="print the pack names as JSON")
    parser.add_argument("--python", default=f"{sys.version_info.major}.{sys.version_info.minor}")
    options = parser.parse_args(argv)
    if options.list:
        print(json.dumps([project.name for project in pack_projects()]))
        return 0
    names = options.pack or [project.name for project in pack_projects()]
    failed = []
    for name in names:
        try:
            test(name, options.python)
        except subprocess.CalledProcessError:
            failed.append(name)
            print(f"FAIL pack {name}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    os.environ.pop("VIRTUAL_ENV", None)
    sys.exit(main())
