"""Test one pack from the built motif-agent wheel, with only that pack's extra installed."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from workspace import ROOT, PackProject, pack_projects

TEST_TOOLS = re.compile(r"^(?:pytest(?:-asyncio|-cov)?|hypothesis)(?![A-Za-z0-9_-])")
REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9._-]+)")
ALLOWED = "MOTIF_PACKS_ALLOWED"
GUARD = "motif_pack_guard"

GUARD_PLUGIN = '''"""scripts/test_pack.py: refuse the packs the tested pack does not list."""

import os
import sys
from importlib.abc import MetaPathFinder

ALLOWED = frozenset(os.environ["MOTIF_PACKS_ALLOWED"].split(","))


class RefuseOtherPacks(MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        parts = name.split(".")
        if parts[:2] == ["motif", "packs"] and len(parts) > 2 and parts[2] not in ALLOWED:
            raise ImportError(
                f"scripts/test_pack.py: {name}: the pack under test does not list "
                f"{parts[2]} in [tool.motif] packs",
                name=name,
            )
        return None


sys.meta_path.insert(0, RefuseOtherPacks())
'''

ISOLATION = """
import importlib, importlib.metadata, importlib.util, json, sys
import motif_pack_guard
from motif.agent.app.pack import find_packs
name, others, foreign = sys.argv[1], sys.argv[2].split(","), sys.argv[3].split(",")
origin = importlib.util.find_spec(f"motif.packs.{name}").origin
refused = []
for other in filter(None, others):
    try:
        importlib.import_module(f"motif.packs.{other}")
    except ImportError:
        refused.append(other)
installed = []
for requirement in filter(None, foreign):
    try:
        importlib.metadata.distribution(requirement)
    except importlib.metadata.PackageNotFoundError:
        continue
    installed.append(requirement)
print(json.dumps({
    "installed": origin.startswith(sys.prefix),
    "distributions": sorted({pack.distribution or "" for pack in find_packs()}),
    "refused": refused,
    "foreign": installed,
}))
"""

DEPENDENCY_LICENSES = """
import json, sys
from importlib.metadata import PackageNotFoundError, distribution
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
found, seen, todo = {}, set(), [("motif-agent", (sys.argv[1],))]
while todo:
    name, wanted = todo.pop()
    key = canonicalize_name(name)
    if (key, wanted) in seen:
        continue
    seen.add((key, wanted))
    try:
        installed = distribution(name)
    except PackageNotFoundError:
        continue
    meta = installed.metadata
    classifiers = meta.get_all("Classifier") or []
    found[key] = {
        "expression": meta.get("License-Expression") or "",
        "classifiers": [c.split(" :: ")[-1] for c in classifiers if c.startswith("License ::")],
        "license": (meta.get("License") or "").strip().split("\\n")[0],
    }
    for text in installed.requires or []:
        requirement = Requirement(text)
        marker = requirement.marker
        if marker is None or any(marker.evaluate({"extra": extra}) for extra in ("", *wanted)):
            todo.append((requirement.name, tuple(sorted(requirement.extras))))
print(json.dumps(found))
"""
PERMISSIVE = frozenset(
    {
        "0BSD",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "CNRI-Python",
        "ISC",
        "MIT",
        "MIT-0",
        "MPL-2.0",
        "PSF-2.0",
        "Unlicense",
    }
)
CLASSIFIERS = {
    "Apache Software License": "Apache-2.0",
    "BSD License": "BSD-3-Clause",
    "ISC License (ISCL)": "ISC",
    "MIT License": "MIT",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "Python Software Foundation License": "PSF-2.0",
    "The Unlicense (Unlicense)": "Unlicense",
}
LICENSE_NAMES = {
    "apache 2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "bsd": "BSD-3-Clause",
    "mit license": "MIT",
    "the mit license (mit)": "MIT",
}
REVIEWED: dict[str, str] = {}
LICENSE_TOKEN = re.compile(r"\(|\)|[A-Za-z0-9.+-]+")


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


def extras(root: Path = ROOT) -> dict[str, list[str]]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    found: dict[str, list[str]] = project["project"]["optional-dependencies"]
    return found


def requirement_names(requirements: list[str]) -> set[str]:
    return {found.group(1).lower() for item in requirements if (found := REQUIREMENT.match(item))}


def plan(project: PackProject, root: Path = ROOT) -> dict[str, Any]:
    """The packs the tests may import, the others, and the requirements that must be absent."""
    allowed = sorted({project.name, *project.packs, *shared_code(project)})
    others = sorted(p.name for p in pack_projects(root) if p.name not in allowed)
    listed = extras(root)
    foreign = set().union(*(requirement_names(listed[o]) for o in others))
    foreign -= requirement_names(listed[project.name])
    return {"allowed": allowed, "others": others, "foreign": sorted(foreign)}


def shared_code(project: PackProject) -> list[str]:
    """motif.packs._shared if the pack uses it; its tests run with the pack's and must cover it."""
    return ["_shared"] if project.shared else []


def run(command: list[str], cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def isolated(interpreter: Path, name: str, chosen: dict[str, Any], env: dict[str, str]) -> None:
    arguments = [name, ",".join(chosen["others"]), ",".join(chosen["foreign"])]
    command = [str(interpreter), "-c", ISOLATION, *arguments]
    found = json.loads(
        subprocess.run(
            command, check=True, capture_output=True, text=True, env=env, cwd=interpreter.parent
        ).stdout
    )
    expected = {
        "installed": True,
        "distributions": ["motif-agent"],
        "refused": chosen["others"],
        "foreign": [],
    }
    if found != expected:
        raise SystemExit(f"scripts/test_pack.py: {name}: the venv is not isolated: {found}")
    print(
        f"ok  {name} comes from the motif-agent wheel; the other packs are refused and "
        f"none of {chosen['foreign'] or 'their requirements'} is installed"
    )


def license_of(name: str, found: dict[str, Any]) -> str | None:
    """A distribution's SPDX expression, from its metadata or REVIEWED; None if unknown."""
    if name in REVIEWED:
        return REVIEWED[name]
    if found["expression"]:
        return str(found["expression"])
    classifiers = [CLASSIFIERS.get(item) for item in found["classifiers"]]
    if classifiers and all(classifiers):
        return " AND ".join(sorted({item for item in classifiers if item}))
    text = str(found["license"]).strip()
    if text.lower() in LICENSE_NAMES:
        return LICENSE_NAMES[text.lower()]
    return text if text and permitted(text) else None


def permitted(expression: str) -> bool:
    """Whether an SPDX expression can be met with PERMISSIVE licenses alone; malformed is False."""
    tokens = LICENSE_TOKEN.findall(expression)
    position = 0

    def either() -> bool:
        nonlocal position
        met = both()
        while position < len(tokens) and tokens[position] == "OR":
            position += 1
            met = both() or met
        return met

    def both() -> bool:
        nonlocal position
        met = single()
        while position < len(tokens) and tokens[position] == "AND":
            position += 1
            met = single() and met
        return met

    def single() -> bool:
        nonlocal position
        if position >= len(tokens):
            raise ValueError(expression)
        token = tokens[position]
        position += 1
        if token == "(":
            met = either()
            if position >= len(tokens) or tokens[position] != ")":
                raise ValueError(expression)
            position += 1
            return met
        if position < len(tokens) and tokens[position] == "WITH":
            position += 2
        return token in PERMISSIVE

    try:
        met = either()
    except ValueError:
        return False
    return met and position == len(tokens)


def license_problems(found: dict[str, dict[str, Any]]) -> list[str]:
    problems = []
    for name, metadata in sorted(found.items()):
        expression = license_of(name, metadata)
        if expression is None:
            problems.append(f"{name}: no license in its metadata; read it and add it to REVIEWED")
        elif not permitted(expression):
            problems.append(f"{name}: {expression} is not one of {', '.join(sorted(PERMISSIVE))}")
    return problems


def licensed(interpreter: Path, name: str, env: dict[str, str]) -> None:
    command = [str(interpreter), "-c", DEPENDENCY_LICENSES, name]
    output = subprocess.run(
        command, check=True, capture_output=True, text=True, env=env, cwd=interpreter.parent
    ).stdout
    found: dict[str, dict[str, Any]] = json.loads(output)
    problems = license_problems(found)
    if problems:
        listed = "\n".join(f"  {problem}" for problem in problems)
        raise SystemExit(f"scripts/test_pack.py: {name}: dependency licenses:\n{listed}")
    print(f"ok  {name}: the {len(found)} distributions it installs are under permissive licenses")


def test(name: str, python: str, root: Path = ROOT) -> None:
    project = find(name, root)
    chosen = plan(project, root)
    with tempfile.TemporaryDirectory() as workdir:
        work = Path(workdir)
        run(["uv", "build", "--wheel", "--quiet", "--out-dir", str(work / "dist"), str(root)])
        [wheel] = (work / "dist").glob("*.whl")
        environment = work / "venv"
        run(["uv", "venv", "--quiet", "--python", python, str(environment)])
        interpreter = environment / "bin" / "python"
        install = ["uv", "pip", "install", "--quiet", "--python", str(interpreter), "--no-sources"]
        run([*install, f"{wheel}[{name}]", *test_tools(root)])
        (work / "guard").mkdir()
        (work / "guard" / f"{GUARD}.py").write_text(GUARD_PLUGIN, encoding="utf-8")
        env = {
            **os.environ,
            "PYTHONPATH": str(work / "guard"),
            ALLOWED: ",".join(chosen["allowed"]),
            "COVERAGE_FILE": str(work / ".coverage"),
        }
        isolated(interpreter, name, chosen, env)
        licensed(interpreter, name, env)
        coverage = [f"--cov=motif.packs.{package}" for package in [name, *shared_code(project)]]
        coverage += ["--cov-branch", "--cov-fail-under=100"]
        options = ["-q", "-p", "no:cacheprovider", "-p", GUARD]
        options += ["--cov-report=term-missing:skip-covered"]
        subprocess.run(
            [str(environment / "bin" / "pytest"), *options, *coverage, "tests"],
            cwd=project.directory,
            env=env,
            check=True,
        )
    print(f"ok  pack {name}: its tests pass with only the core and its extra, coverage 100%")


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
