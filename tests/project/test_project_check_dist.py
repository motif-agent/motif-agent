import importlib.util
import io
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_dist", ROOT / "scripts" / "check_dist.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()
META: dict[str, Any] = checker.project()
VERSION = str(META["version"])
INFO = f"motif_agent-{VERSION}.dist-info"


def metadata(meta: dict[str, Any]) -> str:
    lines = [
        "Metadata-Version: 2.4",
        f"Name: {meta['name']}",
        f"Version: {meta['version']}",
        f"Requires-Python: {meta['requires-python']}",
    ]
    lines += [f"Requires-Dist: {requirement}" for requirement in meta["dependencies"]]
    for extra, requirements in meta["optional-dependencies"].items():
        lines.append(f"Provides-Extra: {extra}")
        lines += [f"Requires-Dist: {item}; extra == '{extra}'" for item in requirements]
    return "\n".join(lines) + "\n"


def entry_points(meta: dict[str, Any]) -> str:
    scripts = "".join(f"{name} = {target}\n" for name, target in meta["scripts"].items())
    return f"[console_scripts]\n{scripts}"


Files = dict[str, bytes]


def wheel_files(meta: dict[str, Any] = META) -> Files:
    files = {name: b"" for name in checker.source_files()}
    files[f"{INFO}/METADATA"] = metadata(meta).encode()
    files[f"{INFO}/entry_points.txt"] = entry_points(meta).encode()
    files[f"{INFO}/licenses/LICENSE"] = b"license"
    return files


def write_wheel(dist: Path, files: Files) -> Path:
    path = dist / f"motif_agent-{VERSION}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def write_sdist(dist: Path, names: list[str]) -> Path:
    path = dist / f"motif_agent-{VERSION}.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            info = tarfile.TarInfo(f"motif_agent-{VERSION}/{name}")
            archive.addfile(info, io.BytesIO(b""))
    return path


def sdist_names() -> list[str]:
    sources = [f"src/{name}" for name in checker.source_files()]
    tests = [path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").rglob("test_*.py")]
    return [*checker.SDIST_REQUIRED, *sources, *tests]


def test_a_complete_wheel_and_sdist_pass(tmp_path: Path) -> None:
    checker.check_wheel(write_wheel(tmp_path, wheel_files()), META, VERSION)
    checker.check_sdist(write_sdist(tmp_path, sdist_names()), VERSION)


def without(name: str) -> Callable[[Files], None]:
    def remove(files: Files) -> None:
        del files[name]

    return remove


def adding(name: str) -> Callable[[Files], None]:
    return lambda files: files.update({name: b""})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (without("motif/agent/py.typed"), "missing source files"),
        (without("motif/agent/sdk/execution/runtime.py"), "missing source files"),
        (without("motif/packs/dart/__init__.py"), "missing source files"),
        (adding("motif/__init__.py"), "namespace packages"),
        (adding("motif/packs/__init__.py"), "namespace packages"),
        (adding("tests/project/test_project_packaging.py"), "not package sources"),
        (without(f"{INFO}/licenses/LICENSE"), "LICENSE"),
    ],
)
def test_a_wheel_with_the_wrong_contents_fails(
    tmp_path: Path, change: Callable[[Files], None], message: str
) -> None:
    files = wheel_files()
    change(files)
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"version": "9.9.9"}, "Version"),
        ({"dependencies": []}, "requires"),
        ({"optional-dependencies": {"sql": ["sqlglot"]}}, "extras"),
        ({"scripts": {}}, "console script"),
    ],
)
def test_a_wheel_whose_metadata_drifts_from_pyproject_fails(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    files = wheel_files({**META, **change})
    if message == "console script":
        files[f"{INFO}/entry_points.txt"] = b"[console_scripts]\n"
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)


@pytest.mark.parametrize(
    "missing", ["README.ko.md", "LICENSE", "tests/project/test_project_packaging.py"]
)
def test_an_sdist_without_its_files_fails(tmp_path: Path, missing: str) -> None:
    names = [name for name in sdist_names() if name != missing]
    with pytest.raises(checker.CheckFailed, match="sdist is missing"):
        checker.check_sdist(write_sdist(tmp_path, names), VERSION)


def test_dist_must_hold_exactly_one_wheel_and_one_sdist(tmp_path: Path) -> None:
    write_wheel(tmp_path, wheel_files())
    with pytest.raises(checker.CheckFailed, match="exactly"):
        checker.artifacts(tmp_path, VERSION)
    write_sdist(tmp_path, sdist_names())
    (tmp_path / "motif_agent-0.0.1-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(checker.CheckFailed, match="exactly"):
        checker.artifacts(tmp_path, VERSION)


def test_a_tag_that_does_not_match_the_version_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert checker.main(["--dist", str(tmp_path), "--tag", "v9.9.9"]) == 1
    assert "does not match the package version" in capsys.readouterr().err


def test_requirements_compare_regardless_of_specifier_order() -> None:
    assert checker._normalized("motif-viewer<0.2,>=0.1") == checker._normalized(
        "motif-viewer >= 0.1, < 0.2"
    )
    assert checker._normalized("A>=1") != checker._normalized("a>=2")


def test_only_import_errors_with_an_install_hint_count_as_missing_extras() -> None:
    hint = "ImportError: x: package is not installed; pip install 'motif-agent[sql]'"
    assert checker._missing_extra(hint)
    assert not checker._missing_extra("ModuleNotFoundError: No module named 'sqlglot'")
    assert not checker._missing_extra("TypeError: pip install 'motif-agent[sql]'")
