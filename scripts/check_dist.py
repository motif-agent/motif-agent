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
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from typing import Any

from set_version import version_problems
from workspace import pack_projects

ROOT = Path(__file__).resolve().parents[1]
CORE_NAME = "motif-agent"
PACK_PREFIX = "motif-pack-"
PACK_ENTRY_POINTS = "motif.packs"
NAMESPACE_MARKERS = ("motif/__init__.py", "motif/packs/__init__.py")
SKIPPED_EXTRAS = frozenset({"docling"})
INSTALL_HINT = "pip install 'motif-agent["
CORE_SDIST_REQUIRED = (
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
PACK_SDIST_REQUIRED = ("pyproject.toml", "README.md", "LICENSE", "PKG-INFO")
QUICK_START_HEADING = "## Quick Start"
INSTALL_CASES = (("core", ""), ("core[ko]", "ko"), ("core[all]", "all"))
OURS = re.compile(rf"^\s*(?:{CORE_NAME}|{PACK_PREFIX}[a-z0-9]+)(?![A-Za-z0-9._-])")

IMPORT_EVERY_MODULE = """
import importlib, json, pkgutil, sys
import motif.agent
hint = sys.argv[1]
failures = {}
count = 0
trees = [(motif.agent.__path__, "motif.agent.")]
try:
    import motif.packs
except ImportError:
    pass
else:
    trees.append((motif.packs.__path__, "motif.packs."))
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
import importlib.util, json
from motif.agent.app.pack import find_packs, load_pack
found = find_packs()
try:
    import motif.packs.ko
except ImportError:
    korean = False
else:
    korean = True
print(json.dumps({
    "agent": importlib.util.find_spec("motif.agent") is not None,
    "ko": korean,
    "packs": sorted(load_pack(pack).name for pack in found),
    "distributions": sorted({pack.distribution or "" for pack in found}),
}))
"""


class CheckFailed(Exception): ...


def fail(message: str) -> None:
    raise CheckFailed(message)


@dataclass(frozen=True)
class Distribution:
    directory: Path
    meta: dict[str, Any]

    @property
    def name(self) -> str:
        return str(self.meta["name"])

    @property
    def pack(self) -> str | None:
        return None if self.name == CORE_NAME else self.name.removeprefix(PACK_PREFIX)

    @property
    def stem(self) -> str:
        return self.name.replace("-", "_")

    @property
    def package_prefix(self) -> str:
        return "motif/agent/" if self.pack is None else f"motif/packs/{self.pack}/"

    @property
    def sources(self) -> Path:
        return self.directory / "src"


def load(directory: Path) -> Distribution:
    found = tomllib.loads((directory / "pyproject.toml").read_text(encoding="utf-8"))
    return Distribution(directory, found["project"])


def distributions(root: Path = ROOT) -> tuple[Distribution, ...]:
    return (load(root), *(load(project.directory) for project in pack_projects(root)))


def project() -> dict[str, Any]:
    return distributions()[0].meta


def run(command: list[str], cwd: str | Path | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        fail(f"command failed ({result.returncode}): {' '.join(command)}\n{result.stderr}")
    return result


def file_names(distribution: Distribution, version: str) -> tuple[str, str]:
    stem = distribution.stem
    return f"{stem}-{version}-py3-none-any.whl", f"{stem}-{version}.tar.gz"


def artifacts(
    dist: Path, version: str, found: Iterable[Distribution]
) -> dict[str, tuple[Path, Path]]:
    expected = {item.name: file_names(item, version) for item in found}
    present = {path.name for path in dist.iterdir() if path.suffix in {".whl", ".gz"}}
    wanted = {name for pair in expected.values() for name in pair}
    if present != wanted:
        fail(
            f"dist/ must hold exactly {len(wanted)} files of version {version}; "
            f"missing {sorted(wanted - present)}, unexpected {sorted(present - wanted)}"
        )
    return {name: (dist / wheel, dist / sdist) for name, (wheel, sdist) in expected.items()}


def files_under(tree: Path) -> Iterator[Path]:
    """Every file below ``tree``, following linked folders such as a pack's ``_shared``."""
    for folder, _, names in os.walk(tree, followlinks=True):
        for name in names:
            yield Path(folder) / name


def source_files(distribution: Distribution) -> set[str]:
    tree = distribution.sources / distribution.package_prefix.rstrip("/")
    return {
        path.relative_to(distribution.sources).as_posix()
        for path in files_under(tree)
        if "__pycache__" not in path.parts and path.suffix != ".pyc"
    }


def check_wheel(wheel: Path, distribution: Distribution, version: str) -> None:
    sources = source_files(distribution)
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        info = f"{distribution.stem}-{version}.dist-info"
        packaged = {name for name in names if not name.startswith(info + "/")}
        for marker in NAMESPACE_MARKERS:
            if marker in names:
                fail(f"{wheel.name} must keep namespace packages without {marker}")
        prefix = distribution.package_prefix
        outside = sorted(name for name in packaged if not name.startswith(prefix))
        if outside:
            fail(f"{wheel.name} carries files outside {prefix}: {outside[:10]}")
        missing = sources - packaged
        if missing:
            fail(f"{wheel.name} is missing source files: {sorted(missing)[:10]}")
        extra = packaged - sources
        if extra:
            fail(f"{wheel.name} carries files that are not package sources: {sorted(extra)[:10]}")
        if f"{info}/licenses/LICENSE" not in names:
            fail(f"{wheel.name} is missing its LICENSE")
        metadata = email.parser.Parser().parsestr(archive.read(f"{info}/METADATA").decode())
        entry_points = archive.read(f"{info}/entry_points.txt").decode()
    check_metadata(wheel.name, metadata, distribution.meta, version)
    check_entry_points(wheel.name, entry_points, distribution)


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


def check_entry_points(where: str, text: str, distribution: Distribution) -> None:
    groups = entry_point_groups(text)
    packs = groups.get(PACK_ENTRY_POINTS, {})
    if distribution.pack is None:
        if packs:
            fail(f"{where} must not declare packs, found {sorted(packs)}")
        for command, target in distribution.meta["scripts"].items():
            if groups.get("console_scripts", {}).get(command) != target:
                fail(f"{where} is missing the console script {command} = {target}")
        return
    expected = {distribution.pack: f"motif.packs.{distribution.pack}:pack"}
    if packs != expected:
        fail(f"{where} must declare only its own pack {expected}, found {packs}")


def _normalized(requirement: str) -> str:
    text = requirement.replace(" ", "")
    found = re.match(r"([A-Za-z0-9._\[\],-]+?)([<>=!~].*)?$", text)
    if found is None:
        fail(f"cannot read the requirement {requirement!r}")
        return text
    specifiers = ",".join(sorted((found.group(2) or "").split(",")))
    return found.group(1).lower() + specifiers


def check_sdist(sdist: Path, distribution: Distribution, version: str) -> None:
    prefix = f"{distribution.stem}-{version}/"
    with tarfile.open(sdist) as archive:
        names = {member.name.removeprefix(prefix) for member in archive.getmembers()}
    required = CORE_SDIST_REQUIRED if distribution.pack is None else PACK_SDIST_REQUIRED
    missing = [name for name in required if name not in names]
    sources = {f"src/{name}" for name in source_files(distribution)}
    missing += sorted(sources - names)[:10]
    tests = sorted(
        path.relative_to(distribution.directory).as_posix()
        for path in files_under(distribution.directory / "tests")
        if path.name.startswith("test_") and path.suffix == ".py"
    )
    missing += [name for name in tests if name not in names]
    if missing or not tests:
        fail(f"{sdist.name} is missing {missing or ['its tests']}")
    foreign = sorted(name for name in names if name.startswith("src/") and name.endswith(".py"))
    foreign = [
        name for name in foreign if not name.startswith(f"src/{distribution.package_prefix}")
    ]
    if foreign:
        fail(f"{sdist.name} carries sources of another distribution: {foreign[:10]}")


def new_environment(workdir: Path, python: str) -> Path:
    environment = workdir / "venv"
    run(["uv", "venv", "--quiet", "--python", python, str(environment)])
    return environment / "bin" / "python"


def fresh_environment(workdir: Path, python: str, *requirements: str) -> Path:
    interpreter = new_environment(workdir, python)
    run(["uv", "pip", "install", "--quiet", "--python", str(interpreter), *requirements])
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
        run([str(interpreter), "-I", "-m", "motif.agent.devtools", "--help"], cwd=workdir)
        printed = run([str(interpreter), "-I", "-c", quick_start()], cwd=workdir).stdout
        expected = quick_start("text")
        if printed != expected:
            fail(f"README quick start printed {printed!r}, expected {expected!r}")
    return f"base install: {modules} modules, CLI and README quick start ok"


def check_extras_install(
    files: dict[str, tuple[Path, Path]], python: str, meta: dict[str, Any]
) -> str:
    extras = sorted(set(meta["optional-dependencies"]) - SKIPPED_EXTRAS)
    core = f"{files[CORE_NAME][0]}[{','.join(extras)}]"
    packs = [str(wheel) for name, (wheel, _) in sorted(files.items()) if name != CORE_NAME]
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = fresh_environment(Path(workdir), python, core, *packs)
        modules = import_every_module(interpreter, allow_missing_extras=False)
    return f"install with extras {extras} and the local pack wheels: all {modules} modules import"


def outside_requirements(found: Iterable[Distribution]) -> list[str]:
    """Requirements that come from the package index: all but the core and the packs."""
    return sorted(
        {
            requirement
            for distribution in found
            for requirement in distribution.meta["dependencies"]
            if not OURS.match(requirement)
        }
    )


def selected(extra: str, found: tuple[Distribution, ...]) -> list[Distribution]:
    """The core and the packs that ``motif-agent[extra]`` installs."""
    if not extra:
        return [found[0]]
    listed = found[0].meta["optional-dependencies"][extra]
    names = {re.split(r"[<>=!~\[; ]", item, maxsplit=1)[0].lower() for item in listed}
    return [found[0], *(item for item in found[1:] if item.name in names)]


def probe(interpreter: Path, workdir: str) -> dict[str, Any]:
    result = run([str(interpreter), "-I", "-c", PROBE_PACKS], cwd=workdir)
    report: dict[str, Any] = json.loads(result.stdout)
    listed = run([str(interpreter.parent / "motif-agent"), "pack", "list"], cwd=workdir).stdout
    report["printed"] = listed.strip()
    report["listed"] = sorted(line.split()[0] for line in listed.splitlines() if "  " in line)
    return report


def check_selective_install(
    dist: Path, python: str, version: str, found: tuple[Distribution, ...], extra: str
) -> dict[str, Any]:
    """Installs from dist/ alone; only requirements outside the project come from the index."""
    wanted = selected(extra, found)
    packs = sorted(item.pack for item in wanted if item.pack is not None)
    requirement = f"{CORE_NAME}[{extra}]=={version}" if extra else f"{CORE_NAME}=={version}"
    with tempfile.TemporaryDirectory() as workdir:
        interpreter = new_environment(Path(workdir), python)
        target = ["--python", str(interpreter)]
        run(["uv", "pip", "install", "--quiet", *target, *outside_requirements(wanted)])
        local = ["--no-index", "--find-links", str(dist)]
        run(["uv", "pip", "install", "--quiet", *target, *local, requirement])
        report = probe(interpreter, workdir)
    expected = sorted(f"{PACK_PREFIX}{pack}" for pack in packs)
    if not report["agent"]:
        fail(f"{requirement}: motif.agent does not import")
    if report["ko"] != ("ko" in packs):
        fail(f"{requirement}: motif.packs.ko {'is missing' if 'ko' in packs else 'imports'}")
    if report["packs"] != packs or report["listed"] != packs:
        fail(f"{requirement}: expected {packs}, found {report['packs']} / {report['listed']}")
    if report["distributions"] != expected:
        fail(f"{requirement}: packs come from {report['distributions']}, expected {expected}")
    return {"requirement": requirement, **report}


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
        help="also install the core alone, with [ko] and with [all] from dist/ in fresh venvs",
    )
    parser.add_argument("--python", default=f"{sys.version_info.major}.{sys.version_info.minor}")
    options = parser.parse_args(argv)
    found = distributions()
    meta = found[0].meta
    version = str(meta["version"])
    try:
        if options.tag is not None and options.tag != f"v{version}":
            fail(f"tag {options.tag} does not match the package version {version}")
        drifted = version_problems()
        if drifted:
            fail("versions and pins disagree:\n" + "\n".join(f"  {item}" for item in drifted))
        print(f"ok  {len(found)} pyprojects have version {version} and exact pins")
        files = artifacts(options.dist, version, found)
        for distribution in found:
            wheel, sdist = files[distribution.name]
            check_wheel(wheel, distribution, version)
            check_sdist(sdist, distribution, version)
            print(f"ok  {wheel.name} holds only {distribution.package_prefix}; sdist has tests")
        print(f"ok  {check_base_install(files[CORE_NAME][0], options.python)}")
        if options.extras:
            print(f"ok  {check_extras_install(files, options.python, meta)}")
        for label, extra in INSTALL_CASES if options.install else ():
            report = check_selective_install(options.dist, options.python, version, found, extra)
            print(f"ok  install {label} ({report['requirement']}) from dist/")
            print(f"    import motif.agent: ok; import motif.packs.ko: {report['ko']}")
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
