import argparse
import email.parser
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from email.message import Message
from pathlib import Path
from typing import Any, NoReturn

from set_version import version_problems
from workspace import (
    ROOT,
    SHARED,
    SHARED_MOTIF,
    SHARED_SOURCE,
    PackProject,
    Rule,
    pack_projects,
    pyproject,
    rule_table,
)

CORE_NAME = "motif-agent"
STEM = "motif_agent"
PACK_ENTRY_POINTS = "motif.packs"
CORE_PREFIX = "motif/agent/"
NAMESPACE_MARKERS = ("motif/__init__.py", "motif/packs/__init__.py")
SKIPPED_EXTRAS = frozenset({"docling"})
INSTALL_HINT = "pip install 'motif-agent["
SDIST_REQUIRED = (
    "pyproject.toml",
    "README.md",
    "README.ko.md",
    "guide/content/en/recipes.html",
    "guide/content/ko/recipes.html",
    "LICENSE",
    "PKG-INFO",
    "scripts/check_dist.py",
    "tests/conftest.py",
)
QUICK_START_HEADING = "## Quick Start"
ALL_EXTRA = "all"
INSTALL_CASES = (("core", ""), ("core[pdf]", "pdf"), ("core[all]", ALL_EXTRA))

IMPORT_EVERY_MODULE = """
import importlib, importlib.util, json, pkgutil, sys
failures = {}
count = 0
spaces = [name for name in ("motif.agent", "motif.packs") if importlib.util.find_spec(name)]
trees = [(importlib.import_module(name).__path__, f"{name}.") for name in spaces]
for path, prefix in trees:
    for found in pkgutil.walk_packages(path, prefix):
        if found.name.endswith("__main__"):
            continue
        count += 1
        try:
            importlib.import_module(found.name)
        except Exception as error:
            failures[found.name] = f"{type(error).__name__}: {error}"
print(json.dumps({"count": count, "failures": failures}))
"""

PROBE_PACKS = """
import json
from motif.agent.app.pack import find_packs, load_pack
found = find_packs()
errors = {}
for pack in found:
    try:
        load_pack(pack)
    except ImportError as error:
        errors[pack.name] = f"{type(error).__name__}: {error}"
    else:
        errors[pack.name] = None
print(json.dumps({
    "packs": [pack.name for pack in found],
    "distributions": sorted({pack.distribution or "" for pack in found}),
    "errors": errors,
}))
"""


class CheckFailed(Exception): ...


def fail(message: str) -> NoReturn:
    raise CheckFailed(message)


def load_meta(root: Path = ROOT) -> dict[str, Any]:
    meta: dict[str, Any] = pyproject(root)["project"]
    return meta


def run(command: list[str], cwd: str | Path | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        fail(f"command failed ({result.returncode}): {' '.join(command)}\n{result.stderr}")
    return result


def file_names(version: str) -> tuple[str, str]:
    return f"{STEM}-{version}-py3-none-any.whl", f"{STEM}-{version}.tar.gz"


def artifacts(dist: Path, version: str) -> tuple[Path, Path]:
    """The wheel and the sdist: dist/ holds these two files and nothing else."""
    wanted = set(file_names(version))
    present = {path.name for path in dist.iterdir() if path.suffix in {".whl", ".gz"}}
    if present != wanted:
        fail(
            f"dist/ must hold exactly {len(wanted)} files of version {version}; "
            f"missing {sorted(wanted - present)}, unexpected {sorted(present - wanted)}"
        )
    wheel, sdist = file_names(version)
    return dist / wheel, dist / sdist


def files_under(tree: Path) -> Iterator[Path]:
    """Every file below ``tree``, following linked folders such as a pack's ``tests/shared``."""
    for folder, _, names in os.walk(tree, followlinks=True):
        for name in names:
            path = Path(folder) / name
            if "__pycache__" not in path.parts and path.suffix != ".pyc":
                yield path


def wheel_files(root: Path = ROOT, packs: Iterable[PackProject] | None = None) -> set[str]:
    """What the wheel must hold: motif/agent/, each pack's motif/packs/<name>/, the shared code."""
    sources = root / "src"
    found = {path.relative_to(sources).as_posix() for path in files_under(sources / "motif")}
    shared = root / SHARED_MOTIF
    found |= {path.relative_to(shared.parent).as_posix() for path in files_under(shared)}
    for project in pack_projects(root) if packs is None else packs:
        found |= {
            path.relative_to(project.directory / "src").as_posix()
            for path in files_under(project.source)
        }
    return found


def pack_prefixes(packs: Iterable[PackProject]) -> tuple[str, ...]:
    return (*(f"motif/packs/{project.name}/" for project in packs), "motif/packs/_shared/")


def check_wheel(wheel: Path, meta: dict[str, Any], version: str, root: Path = ROOT) -> None:
    packs = pack_projects(root)
    expected = wheel_files(root, packs)
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        info = f"{STEM}-{version}.dist-info"
        packaged = {name for name in names if not name.startswith(info + "/")}
        for marker in NAMESPACE_MARKERS:
            if marker in names:
                fail(f"{wheel.name} must keep namespace packages without {marker}")
        prefixes = (CORE_PREFIX, *pack_prefixes(packs))
        outside = sorted(name for name in packaged if not name.startswith(prefixes))
        if outside:
            fail(f"{wheel.name} carries files outside motif/agent/ and the packs: {outside[:10]}")
        missing = expected - packaged
        if missing:
            fail(f"{wheel.name} is missing source files: {sorted(missing)[:10]}")
        extra = packaged - expected
        if extra:
            fail(f"{wheel.name} carries files that are not package sources: {sorted(extra)[:10]}")
        if f"{info}/licenses/LICENSE" not in names:
            fail(f"{wheel.name} is missing its LICENSE")
        metadata = email.parser.Parser().parsestr(archive.read(f"{info}/METADATA").decode())
        entry_points = archive.read(f"{info}/entry_points.txt").decode()
    check_metadata(wheel.name, metadata, meta, version)
    check_entry_points(wheel.name, entry_points, meta, packs)


def check_metadata(where: str, metadata: Message, meta: dict[str, Any], version: str) -> None:
    expected = {
        "Name": str(meta["name"]),
        "Version": version,
        "Requires-Python": str(meta["requires-python"]),
        "License-Expression": str(meta["license"]),
    }
    for field, value in expected.items():
        if metadata[field] != value:
            fail(f"{where} METADATA {field} is {metadata[field]!r}, expected {value!r}")
    required = sorted(
        _normalized(requirement)
        for requirement in metadata.get_all("Requires-Dist") or []
        if "extra ==" not in requirement
    )
    declared = sorted(_normalized(requirement) for requirement in meta["dependencies"])
    if required != declared:
        fail(f"{where} requires {required}, pyproject declares {declared}")
    extras = set(metadata.get_all("Provides-Extra") or [])
    if extras != set(meta.get("optional-dependencies", {})):
        fail(f"{where} extras {sorted(extras)} differ from pyproject")


def entry_point_groups(text: str) -> dict[str, dict[str, str]]:
    groups: dict[str, dict[str, str]] = {}
    current: dict[str, str] = {}
    for line in (raw.strip() for raw in text.splitlines()):
        if line.startswith("[") and line.endswith("]"):
            current = groups.setdefault(line[1:-1], {})
        elif "=" in line:
            name, target = line.split("=", 1)
            current[name.strip()] = target.strip()
    return groups


def check_entry_points(
    where: str, text: str, meta: dict[str, Any], packs: Iterable[PackProject]
) -> None:
    groups = entry_point_groups(text)
    for command, target in meta["scripts"].items():
        if groups.get("console_scripts", {}).get(command) != target:
            fail(f"{where} is missing the console script {command} = {target}")
    expected = {project.name: f"motif.packs.{project.name}:pack" for project in packs}
    found = groups.get(PACK_ENTRY_POINTS, {})
    if found != expected:
        fail(f"{where} must declare every pack in packs/ {expected}, found {found}")


def _normalized(requirement: str) -> str:
    text = requirement.replace(" ", "")
    found = re.match(r"([A-Za-z0-9._\[\],-]+?)([<>=!~].*)?$", text)
    if found is None:
        fail(f"cannot read the requirement {requirement!r}")
    specifiers = ",".join(sorted((found.group(2) or "").split(",")))
    return found.group(1).lower() + specifiers


def sdist_files(root: Path = ROOT) -> list[str]:
    """What the sdist must hold: the required files, every source and every test module."""
    names = [*SDIST_REQUIRED]
    trees = [root / "src" / "motif", root / SHARED_SOURCE]
    tests = [root / "tests", root / SHARED / "tests"]
    for project in pack_projects(root):
        names += [
            f"{project.directory.relative_to(root).as_posix()}/{name}"
            for name in ("pyproject.toml", "README.md")
        ]
        trees.append(project.source)
        tests.append(project.tests)
    for tree in trees:
        names += sorted(path.relative_to(root).as_posix() for path in files_under(tree))
    for tree in tests:
        names += sorted(
            path.relative_to(root).as_posix()
            for path in files_under(tree)
            if path.name.startswith("test_") and path.suffix == ".py"
        )
    return names


def check_sdist(sdist: Path, version: str, root: Path = ROOT) -> None:
    prefix = f"{STEM}-{version}/"
    with tarfile.open(sdist) as archive:
        members = archive.getmembers()
    links = sorted(member.name for member in members if member.issym() or member.islnk())
    if links:
        fail(f"{sdist.name} must hold real files, not links: {links[:10]}")
    names = {member.name.removeprefix(prefix) for member in members}
    missing = [name for name in sdist_files(root) if name not in names]
    if missing:
        fail(f"{sdist.name} is missing {missing[:10]}")


def new_environment(workdir: Path, python: str) -> Path:
    environment = workdir / "venv"
    run(["uv", "venv", "--quiet", "--python", python, str(environment)])
    return environment / "bin" / "python"


def fresh_environment(workdir: Path, python: str, *requirements: str) -> Path:
    interpreter = new_environment(workdir, python)
    run(["uv", "pip", "install", "--quiet", "--python", str(interpreter), *requirements])
    return interpreter


def import_every_module(interpreter: Path, *, allow_missing_extras: bool) -> int:
    result = run([str(interpreter), "-I", "-c", IMPORT_EVERY_MODULE], cwd="/")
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


def quick_start(language: str = "python") -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index(QUICK_START_HEADING) :]
    fence = f"```{language}\n"
    start = section.index(fence) + len(fence)
    return section[start : section.index("```", start)]


def check_base_install(wheel: Path, python: str) -> str:
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = fresh_environment(Path(workdir), python, str(wheel))
        modules = import_every_module(interpreter, allow_missing_extras=True)
        command = interpreter.parent / "motif-agent"
        usage = run([str(command), "--help"], cwd=workdir).stdout
        if not usage.startswith("usage: motif-agent"):
            fail(f"motif-agent --help printed {usage[:80]!r}")
        run([str(interpreter), "-I", "-m", "motif.agent.cli", "--help"], cwd=workdir)
        printed = run([str(interpreter), "-I", "-c", quick_start()], cwd=workdir).stdout
        expected = quick_start("text")
        if printed != expected:
            fail(f"README quick start printed {printed!r}, expected {expected!r}")
    return f"base install: {modules} modules, CLI and README quick start ok"


def check_extras_install(wheel: Path, python: str, meta: dict[str, Any]) -> str:
    extras = sorted(set(meta["optional-dependencies"]) - SKIPPED_EXTRAS)
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = fresh_environment(Path(workdir), python, f"{wheel}[{','.join(extras)}]")
        modules = import_every_module(interpreter, allow_missing_extras=False)
    return f"install with extras {extras}: all {modules} modules import"


def outside_requirements(meta: dict[str, Any], extra: str) -> list[str]:
    """What ``motif-agent[extra]`` needs from the package index: all but motif-agent itself."""
    listed = [*meta["dependencies"], *(meta["optional-dependencies"][extra] if extra else ())]
    return sorted(set(listed))


def needs_extra(meta: dict[str, Any], pack: str, extra: str) -> bool:
    """True when the pack's own extra lists something that ``motif-agent[extra]`` leaves out."""
    extras = meta["optional-dependencies"]
    installed = set(extras[extra]) if extra else set()
    return not set(extras[pack]) <= installed


def probe(interpreter: Path, workdir: str) -> dict[str, Any]:
    result = run([str(interpreter), "-I", "-c", PROBE_PACKS], cwd=workdir)
    report: dict[str, Any] = json.loads(result.stdout)
    listed = run([str(interpreter.parent / "motif-agent"), "pack", "list"], cwd=workdir).stdout
    report["printed"] = listed.strip()
    report["listed"] = sorted(line.split()[0] for line in listed.splitlines() if "  " in line)
    return report


def all_extra_problems(meta: dict[str, Any], packs: Iterable[PackProject]) -> list[str]:
    """Each pack has an extra, and ``all`` lists every requirement of every pack's extra."""
    extras = meta["optional-dependencies"]
    listed = {_normalized(requirement) for requirement in extras.get(ALL_EXTRA, ())}
    found: list[str] = []
    for project in packs:
        if project.name not in extras:
            found.append(f"pyproject.toml: pack {project.name} has no extra of its own")
            continue
        found += [
            f"pyproject.toml: the {ALL_EXTRA} extra leaves out {requirement!r} of the "
            f"{project.name} extra"
            for requirement in extras[project.name]
            if _normalized(requirement) not in listed
        ]
    return found


def load_problems(report: dict[str, Any], meta: dict[str, Any], extra: str) -> list[str]:
    """A pack loads, or fails with the hint for its missing extra; under ``all`` none is missing."""
    found = []
    for pack, error in sorted(report["errors"].items()):
        if error is None:
            continue
        hint = f"pip install 'motif-agent[{pack}]'"
        missing_extra = extra != ALL_EXTRA and needs_extra(meta, pack, extra)
        if not missing_extra or hint not in error:
            found.append(f"{pack}: {error}")
    return found


def check_selective_install(
    dist: Path, python: str, version: str, meta: dict[str, Any], extra: str
) -> dict[str, Any]:
    """Installs from dist/ alone; only requirements outside the project come from the index."""
    packs = sorted(project.name for project in pack_projects())
    requirement = f"{CORE_NAME}[{extra}]=={version}" if extra else f"{CORE_NAME}=={version}"
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = new_environment(Path(workdir), python)
        target = ["--python", str(interpreter)]
        outside = outside_requirements(meta, extra)
        if outside:
            run(["uv", "pip", "install", "--quiet", *target, *outside])
        local = ["--no-index", "--find-links", str(dist)]
        run(["uv", "pip", "install", "--quiet", *target, *local, requirement])
        report = probe(interpreter, workdir)
    if sorted(report["packs"]) != packs or report["listed"] != packs:
        fail(f"{requirement}: expected {packs}, found {report['packs']} / {report['listed']}")
    if report["distributions"] != [CORE_NAME]:
        fail(f"{requirement}: packs come from {report['distributions']}, expected {CORE_NAME}")
    problems = load_problems(report, meta, extra)
    if problems:
        fail(f"{requirement}: packs failed to load:\n" + "\n".join(f"  {p}" for p in problems))
    return {"requirement": requirement, **report}


RULES = (
    Rule(
        "DST101",
        "루트 `pyproject.toml`",
        "버전이 릴리스 형식(`1.2.3`, `1.2.3rc1` 등)이 아님",
    ),
    Rule(
        "DST102",
        "README·`docs/`·`guide/`의 버전 표기(`motif-agent==`, "
        "`guide/site/home.html`·`build.py`의 `v<버전>`)",
        "`pyproject.toml`의 버전과 다름",
    ),
    Rule(
        "DST103",
        "런타임 의존성, extra, dependency group",
        "`motif-pack-*`를 요구함",
    ),
    Rule(
        "DST104",
        "팩 폴더의 `pyproject.toml`",
        "`[project]` 표가 있음",
    ),
    Rule(
        "DST105",
        "`--tag`(기본값 `RELEASE_TAG`)",
        "`v<버전>`과 다름",
    ),
    Rule(
        "DST106",
        "`dist/`",
        "`motif_agent`의 wheel(`.whl`) 하나와 sdist(`.tar.gz`) 하나가 아님",
    ),
    Rule(
        "DST107",
        "wheel 파일",
        "`motif/__init__.py`나 `motif/packs/__init__.py`가 있거나, "
        "`motif/agent/`·`motif/packs/<팩>/` 밖의 파일이 있거나, 파일 목록이 소스 트리(링크를 "
        "따라간 `_shared` 포함)와 다르거나, `LICENSE`가 없음",
    ),
    Rule(
        "DST108",
        "wheel 메타데이터",
        "이름, 버전, Python 범위, 라이선스, 의존성, extra가 `pyproject.toml`과 다르거나, "
        "entry point가 console script와 `packs/`의 모든 팩(`motif.packs`)이 아님",
    ),
    Rule(
        "DST109",
        "sdist",
        "`pyproject.toml`, `PKG-INFO`, 영어·한국어 README, recipes 문서, `LICENSE`, "
        "`check_dist.py`, `tests/conftest.py`, 코어 소스, `packs/_shared`, 팩마다 "
        "`pyproject.toml`·`README.md`·소스·모든 `test_*.py` 중 빠진 것이 있거나, 링크가 있음",
    ),
    Rule(
        "DST110",
        "코어만 설치한 새 가상 환경",
        "`motif.agent.*`·`motif.packs.*` import가 `pip install 'motif-agent[`를 안내하는 "
        "`ImportError` 밖의 이유로 실패하거나, `motif-agent --help`가 `usage: motif-agent`로 "
        "시작하지 않거나, `python -m motif.agent.cli --help`가 실패하거나, README Quick "
        "Start 출력이 다름",
    ),
    Rule(
        "DST111",
        "`--extras`: `docling`을 뺀 모든 extra를 설치한 새 가상 환경",
        "모듈 import가 실패함",
    ),
    Rule(
        "DST112",
        "`--install`: `dist/`에서만 `core`, `core[pdf]`, `core[all]`을 설치한 새 가상 환경",
        "모든 팩이 `find_packs()`와 `motif-agent pack list`에 배포본 `motif-agent`로 나오지 "
        "않거나, `load_pack`이 설치하지 않은 extra 안내 밖의 이유로 실패함(`core[all]`에서는 "
        "어떤 이유로든 실패함)",
    ),
    Rule(
        "DST113",
        "루트 `pyproject.toml`의 extra",
        "팩에 같은 이름의 extra가 없거나, `all` extra가 어느 팩 extra의 요구사항을 빠뜨림",
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="check built distributions before release")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--tag",
        default=os.environ.get("RELEASE_TAG") or None,
        help="release tag that must match the version, e.g. v0.1.0 (default: $RELEASE_TAG)",
    )
    parser.add_argument("--extras", action="store_true", help="also install with every extra")
    parser.add_argument(
        "--install",
        action="store_true",
        help="also install the core alone, with [pdf] and with [all] from dist/ in fresh venvs",
    )
    parser.add_argument("--python", default=f"{sys.version_info.major}.{sys.version_info.minor}")
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the rule table of CONTRIBUTING.ko.md section 14 and exit",
    )
    options = parser.parse_args(argv)
    if options.table:
        print(rule_table(RULES))
        return 0
    meta = load_meta()
    version = str(meta["version"])
    try:
        if options.tag is not None and options.tag != f"v{version}":
            fail(f"tag {options.tag} does not match the package version {version}")
        drifted = version_problems()
        if drifted:
            fail("versions and packs disagree:\n" + "\n".join(f"  {item}" for item in drifted))
        uncovered = all_extra_problems(meta, pack_projects())
        if uncovered:
            fail(f"the {ALL_EXTRA} extra is incomplete:\n" + "\n".join(f"  {i}" for i in uncovered))
        print(f"ok  pyproject.toml has version {version} and no pack is a distribution")
        print(f"ok  each pack has an extra, and [{ALL_EXTRA}] holds every pack's requirements")
        wheel, sdist = artifacts(options.dist, version)
        check_wheel(wheel, meta, version)
        check_sdist(sdist, version)
        count = len(pack_projects())
        print(f"ok  {wheel.name} holds motif/agent/ and {count} packs; the sdist has the tests")
        print(f"ok  {check_base_install(wheel, options.python)}")
        if options.extras:
            print(f"ok  {check_extras_install(wheel, options.python, meta)}")
        for label, extra in INSTALL_CASES if options.install else ():
            report = check_selective_install(options.dist, options.python, version, meta, extra)
            missing = sorted(name for name, error in report["errors"].items() if error)
            print(f"ok  install {label} ({report['requirement']}) from dist/")
            print(f"    packs that need their extra to load: {missing or 'none'}")
            print("    motif-agent pack list:")
            for line in report["printed"].splitlines():
                print(f"      {line}")
    except CheckFailed as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.environ.pop("VIRTUAL_ENV", None)
    sys.exit(main())
