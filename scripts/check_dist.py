"""배포 전 빌드 검사: dist/의 wheel·sdist를 사용자가 설치하는 방식 그대로 확인한다.

    uv run python scripts/check_dist.py [--tag v0.1.0] [--extras] [--python 3.12]
    RELEASE_TAG=v0.1.0 make release-check

검사 항목
- dist/에 현재 버전의 wheel과 sdist가 하나씩만 있고, --tag(또는 RELEASE_TAG)가 있으면
  버전과 일치한다.
- wheel: src/motif/agent의 파일이 모두 들어 있고 그 밖의 패키지(motif/__init__.py, tests)는 없다.
- wheel METADATA: 이름·버전·Python 하한·필수 의존성·extras·진입점이 pyproject.toml과 같다.
- sdist: 소스, 시험, README, LICENSE, pyproject.toml이 들어 있다.
- 기본 설치(필수 의존성만): 모든 모듈을 가져오고, 실패는 설치 안내가 있는 선택 의존성뿐이다.
  motif-agent 명령, python -m motif.agent.devtools, README 퀵스타트가 동작한다.
- --extras: 무거운 docling을 뺀 모든 extra로 설치해 모든 모듈을 가져온다.
"""

import argparse
import email.parser
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src"
SKIPPED_EXTRAS = frozenset({"docling"})
INSTALL_HINT = "pip install 'motif-agent["
SDIST_REQUIRED = (
    "pyproject.toml",
    "README.md",
    "README.ko.md",
    "docs/recipes.md",
    "docs/recipes.ko.md",
    "LICENSE",
    "PKG-INFO",
    "scripts/check_dist.py",
    "tests/conftest.py",
)
QUICK_START_HEADING = "## Quick start"

IMPORT_EVERY_MODULE = """
import importlib, json, pkgutil, sys
import motif.agent
hint = sys.argv[1]
failures = {}
count = 0
for found in pkgutil.walk_packages(motif.agent.__path__, "motif.agent."):
    if found.name.endswith("__main__"):
        continue
    count += 1
    try:
        importlib.import_module(found.name)
    except Exception as error:
        failures[found.name] = f"{type(error).__name__}: {error}"
print(json.dumps({"count": count, "failures": failures}))
"""


class CheckFailed(Exception): ...


def fail(message: str) -> None:
    raise CheckFailed(message)


def project() -> dict[str, Any]:
    found: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project: dict[str, Any] = found["project"]
    return project


def run(command: list[str], cwd: str | Path | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        fail(f"command failed ({result.returncode}): {' '.join(command)}\n{result.stderr}")
    return result


def artifacts(dist: Path, version: str) -> tuple[Path, Path]:
    found = sorted(path.name for path in dist.iterdir() if path.suffix in {".whl", ".gz"})
    wheel = f"motif_agent-{version}-py3-none-any.whl"
    sdist = f"motif_agent-{version}.tar.gz"
    if found != sorted([wheel, sdist]):
        fail(f"dist/ must hold exactly {wheel} and {sdist}, found {found}")
    return dist / wheel, dist / sdist


def source_files() -> set[str]:
    return {
        path.relative_to(PACKAGE_ROOT).as_posix()
        for path in (PACKAGE_ROOT / "motif" / "agent").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }


def check_wheel(wheel: Path, meta: dict[str, Any], version: str) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        info = f"motif_agent-{version}.dist-info"
        packaged = {name for name in names if not name.startswith(info + "/")}
        missing = source_files() - packaged
        if missing:
            fail(f"wheel is missing source files: {sorted(missing)[:10]}")
        extra = packaged - source_files()
        if extra:
            fail(f"wheel carries files that are not package sources: {sorted(extra)[:10]}")
        if "motif/__init__.py" in names:
            fail("wheel must keep motif a namespace package (no motif/__init__.py)")
        if f"{info}/licenses/LICENSE" not in names:
            fail("wheel is missing its LICENSE")
        metadata = email.parser.Parser().parsestr(archive.read(f"{info}/METADATA").decode())
        entry_points = archive.read(f"{info}/entry_points.txt").decode()
    expected = {
        "Name": str(meta["name"]),
        "Version": version,
        "Requires-Python": str(meta["requires-python"]),
    }
    for field, value in expected.items():
        if metadata[field] != value:
            fail(f"wheel METADATA {field} is {metadata[field]!r}, expected {value!r}")
    required = sorted(
        _normalized(requirement)
        for requirement in metadata.get_all("Requires-Dist") or []
        if "extra ==" not in requirement
    )
    declared = sorted(_normalized(requirement) for requirement in meta["dependencies"])
    if required != declared:
        fail(f"wheel requires {required}, pyproject declares {declared}")
    extras = set(metadata.get_all("Provides-Extra") or [])
    if extras != set(meta["optional-dependencies"]):
        fail(f"wheel extras {sorted(extras)} differ from pyproject")
    for command, target in meta["scripts"].items():
        if f"{command} = {target}" not in entry_points:
            fail(f"wheel is missing the console script {command} = {target}")


def _normalized(requirement: str) -> str:
    text = requirement.replace(" ", "")
    found = re.match(r"([A-Za-z0-9._\[\],-]+?)([<>=!~].*)?$", text)
    if found is None:
        fail(f"cannot read the requirement {requirement!r}")
        return text
    specifiers = ",".join(sorted((found.group(2) or "").split(",")))
    return found.group(1).lower() + specifiers


def check_sdist(sdist: Path, version: str) -> None:
    prefix = f"motif_agent-{version}/"
    with tarfile.open(sdist) as archive:
        names = {member.name.removeprefix(prefix) for member in archive.getmembers()}
    missing = [name for name in SDIST_REQUIRED if name not in names]
    sources = {f"src/{name}" for name in source_files()}
    missing += sorted(sources - names)[:10]
    tests = sorted(
        path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").rglob("test_*.py")
    )
    missing += [name for name in tests if name not in names]
    if missing:
        fail(f"sdist is missing {missing}")


def fresh_environment(workdir: Path, python: str, requirement: str) -> Path:
    environment = workdir / "venv"
    run(["uv", "venv", "--quiet", "--python", python, str(environment)])
    interpreter = environment / "bin" / "python"
    run(["uv", "pip", "install", "--quiet", "--python", str(interpreter), requirement])
    return interpreter


def import_every_module(interpreter: Path, *, allow_missing_extras: bool) -> int:
    result = run([str(interpreter), "-I", "-c", IMPORT_EVERY_MODULE, INSTALL_HINT], cwd="/")
    report = json.loads(result.stdout)
    failures: dict[str, str] = report["failures"]
    unexpected = {
        name: reason
        for name, reason in failures.items()
        if not (allow_missing_extras and _missing_extra(reason))
    }
    if unexpected:
        listed = "\n".join(f"  {name}: {reason}" for name, reason in sorted(unexpected.items()))
        fail(f"modules failed to import:\n{listed}")
    return int(report["count"])


def _missing_extra(reason: str) -> bool:
    return reason.startswith(("ImportError", "ModuleNotFoundError")) and INSTALL_HINT in reason


def quick_start() -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index(QUICK_START_HEADING) :]
    start = section.index("```python\n") + len("```python\n")
    return section[start : section.index("```", start)]


def check_base_install(wheel: Path, python: str) -> str:
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = fresh_environment(Path(workdir), python, str(wheel))
        modules = import_every_module(interpreter, allow_missing_extras=True)
        command = interpreter.parent / "motif-agent"
        usage = run([str(command), "--help"], cwd=workdir).stdout
        if not usage.startswith("usage: motif-agent"):
            fail(f"motif-agent --help printed {usage[:80]!r}")
        run([str(interpreter), "-I", "-m", "motif.agent.devtools", "--help"], cwd=workdir)
        printed = run([str(interpreter), "-I", "-c", quick_start()], cwd=workdir).stdout
        if printed.strip() != "release":
            fail(f"README quick start printed {printed!r}, expected 'release'")
    return f"base install: {modules} modules, CLI and README quick start ok"


def check_extras_install(wheel: Path, python: str, meta: dict[str, Any]) -> str:
    extras = sorted(set(meta["optional-dependencies"]) - SKIPPED_EXTRAS)
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = fresh_environment(Path(workdir), python, f"{wheel}[{','.join(extras)}]")
        modules = import_every_module(interpreter, allow_missing_extras=False)
    return f"install with extras {extras}: all {modules} modules import"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="check built distributions before release")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--tag",
        default=os.environ.get("RELEASE_TAG") or None,
        help="release tag that must match the version, e.g. v0.1.0 (default: $RELEASE_TAG)",
    )
    parser.add_argument("--extras", action="store_true", help="also install with every extra")
    parser.add_argument("--python", default=f"{sys.version_info.major}.{sys.version_info.minor}")
    options = parser.parse_args(argv)
    meta = project()
    version = str(meta["version"])
    try:
        if options.tag is not None and options.tag != f"v{version}":
            fail(f"tag {options.tag} does not match the package version {version}")
        wheel, sdist = artifacts(options.dist, version)
        check_wheel(wheel, meta, version)
        print(f"ok  wheel {wheel.name}: contents and metadata match pyproject.toml")
        check_sdist(sdist, version)
        print(f"ok  sdist {sdist.name}: sources, tests, READMEs and LICENSE present")
        print(f"ok  {check_base_install(wheel, options.python)}")
        if options.extras:
            print(f"ok  {check_extras_install(wheel, options.python, meta)}")
    except CheckFailed as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.environ.pop("VIRTUAL_ENV", None)
    sys.exit(main())
