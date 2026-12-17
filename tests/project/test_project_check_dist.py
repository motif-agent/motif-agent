import io
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import check_dist as checker
import workspace

ROOT = Path(__file__).resolve().parents[2]
META = checker.load_meta()
VERSION = str(META["version"])
PACKS = workspace.pack_projects(ROOT)
REQUIRES_PACKS = pytest.mark.skipif(not PACKS, reason="no packs/ in this repository")
INFO = f"{checker.STEM}-{VERSION}.dist-info"

Files = dict[str, bytes]


def metadata(meta: dict[str, Any]) -> str:
    lines = [
        "Metadata-Version: 2.4",
        f"Name: {meta['name']}",
        f"Version: {meta['version']}",
        f"Requires-Python: {meta['requires-python']}",
        f"License-Expression: {meta['license']}",
    ]
    lines += [f"Requires-Dist: {requirement}" for requirement in meta["dependencies"]]
    for extra, requirements in meta.get("optional-dependencies", {}).items():
        lines.append(f"Provides-Extra: {extra}")
        lines += [f"Requires-Dist: {item}; extra == '{extra}'" for item in requirements]
    return "\n".join(lines) + "\n"


def entry_points() -> str:
    scripts = "".join(f"{name} = {target}\n" for name, target in META["scripts"].items())
    packs = "".join(f"{p.name} = motif.packs.{p.name}:pack\n" for p in PACKS)
    return f"[console_scripts]\n{scripts}\n[motif.packs]\n{packs}"


def wheel_files(meta: dict[str, Any] | None = None) -> Files:
    files = {name: b"" for name in checker.wheel_files(ROOT)}
    files[f"{INFO}/METADATA"] = metadata(meta or META).encode()
    files[f"{INFO}/entry_points.txt"] = entry_points().encode()
    files[f"{INFO}/licenses/LICENSE"] = b"license"
    return files


def write_wheel(dist: Path, files: Files) -> Path:
    path = dist / checker.file_names(VERSION)[0]
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def write_sdist(dist: Path, names: list[str], links: tuple[str, ...] = ()) -> Path:
    path = dist / checker.file_names(VERSION)[1]
    prefix = f"{checker.STEM}-{VERSION}/"
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            archive.addfile(tarfile.TarInfo(prefix + name), io.BytesIO())
        for name in links:
            link = tarfile.TarInfo(prefix + name)
            link.type = tarfile.SYMTYPE
            archive.addfile(link.replace(linkname="../../../_shared/tests"))
    return path


def write_all(dist: Path) -> None:
    write_wheel(dist, wheel_files())
    write_sdist(dist, checker.sdist_files(ROOT))


@REQUIRES_PACKS
def test_the_wheel_holds_the_core_and_every_pack_with_its_shared_code() -> None:
    names = checker.wheel_files(ROOT)
    assert "motif/agent/py.typed" in names and "motif/packs/ko/py.typed" in names
    assert {name.split("/")[2] for name in names if name.startswith("motif/packs/")} == {
        *(p.name for p in PACKS),
        "_shared",
    }
    shared = {name for name in names if "/_shared/" in name}
    assert shared and all(name.startswith("motif/packs/_shared/") for name in shared)
    assert not any(name.startswith(("tests/", "packs/")) for name in names)


def test_a_complete_wheel_and_sdist_pass(tmp_path: Path) -> None:
    write_all(tmp_path)
    wheel, sdist = checker.artifacts(tmp_path, VERSION)
    checker.check_wheel(wheel, META, VERSION)
    checker.check_sdist(sdist, VERSION)


def without(name: str) -> Callable[[Files], None]:
    def remove(files: Files) -> None:
        del files[name]

    return remove


def adding(name: str) -> Callable[[Files], None]:
    return lambda files: files.update({name: b""})


def without_license(files: Files) -> None:
    del files[next(name for name in files if name.endswith("/licenses/LICENSE"))]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (without("motif/agent/py.typed"), "missing source files"),
        (without("motif/agent/sdk/execution/runtime.py"), "missing source files"),
        pytest.param(
            without("motif/packs/ko/py.typed"), "missing source files", marks=REQUIRES_PACKS
        ),
        pytest.param(
            without("motif/packs/_shared/archive.py"), "missing source files", marks=REQUIRES_PACKS
        ),
        (adding("motif/__init__.py"), "namespace packages without motif/__init__.py"),
        (adding("motif/packs/__init__.py"), "without motif/packs/__init__.py"),
        (adding("motif/packs/sw/number.py"), "outside motif/agent/ and the packs"),
        (adding("tests/project/test_project_packaging.py"), "outside motif/agent/"),
        (adding("motif/agent/notes.txt"), "not package sources"),
        pytest.param(
            adding("motif/packs/ko/notes.txt"), "not package sources", marks=REQUIRES_PACKS
        ),
        (without_license, "LICENSE"),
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
        ({"license": "MIT"}, "License-Expression"),
        ({"dependencies": ["extra-dependency>=1"]}, "requires"),
        ({"optional-dependencies": {"sql": ["sqlglot"]}}, "extras"),
    ],
)
def test_a_wheel_whose_metadata_drifts_from_pyproject_fails(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    files = wheel_files({**META, **change})
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("motif-agent = motif.agent.cli.commands:main\n", "", "console script"),
        pytest.param(
            "ko = motif.packs.ko:pack\n", "", "must declare every pack", marks=REQUIRES_PACKS
        ),
        pytest.param(
            "ko = motif.packs.ko:pack\n",
            "ko = motif.packs.kr:pack\n",
            "must declare every pack",
            marks=REQUIRES_PACKS,
        ),
        ("[motif.packs]\n", "[motif.packs]\nsw = motif.packs.sw:pack\n", "every pack"),
    ],
)
def test_entry_points_name_the_command_and_exactly_the_packs(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    files = wheel_files()
    assert old in entry_points()
    files[f"{INFO}/entry_points.txt"] = entry_points().replace(old, new).encode()
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)


def test_entry_point_groups_are_read_per_section() -> None:
    text = "[console_scripts]\nmotif-agent = a:b\n\n[motif.packs]\n ko = motif.packs.ko:pack \n"
    assert checker.entry_point_groups(text) == {
        "console_scripts": {"motif-agent": "a:b"},
        "motif.packs": {"ko": "motif.packs.ko:pack"},
    }


@pytest.mark.parametrize(
    "missing",
    [
        "README.ko.md",
        "LICENSE",
        "tests/project/test_project_packaging.py",
        pytest.param("packs/_shared/src/motif/packs/_shared/archive.py", marks=REQUIRES_PACKS),
        pytest.param("packs/_shared/tests/test_shared_archive.py", marks=REQUIRES_PACKS),
        pytest.param("packs/language/ko/README.md", marks=REQUIRES_PACKS),
        pytest.param("packs/language/ko/pyproject.toml", marks=REQUIRES_PACKS),
        pytest.param("packs/language/ko/tests/test_ko_number.py", marks=REQUIRES_PACKS),
        pytest.param("packs/language/ko/tests/shared/test_shared_dates.py", marks=REQUIRES_PACKS),
        pytest.param(
            "packs/integration/dart/src/motif/packs/dart/transport.py", marks=REQUIRES_PACKS
        ),
        pytest.param("packs/format/xlsx/tests/shared/test_shared_checks.py", marks=REQUIRES_PACKS),
    ],
)
def test_an_sdist_without_its_files_fails(tmp_path: Path, missing: str) -> None:
    names = checker.sdist_files(ROOT)
    assert missing in names
    names.remove(missing)
    with pytest.raises(checker.CheckFailed, match="is missing"):
        checker.check_sdist(write_sdist(tmp_path, names), VERSION)


def test_an_sdist_that_keeps_a_link_fails(tmp_path: Path) -> None:
    shared = "packs/format/xlsx/tests/shared"
    names = [name for name in checker.sdist_files(ROOT) if not name.startswith(shared)]
    with pytest.raises(checker.CheckFailed, match="must hold real files, not links"):
        checker.check_sdist(write_sdist(tmp_path, names, (shared,)), VERSION)


def test_dist_must_hold_exactly_the_wheel_and_the_sdist_of_one_version(tmp_path: Path) -> None:
    write_all(tmp_path)
    (tmp_path / checker.file_names(VERSION)[0]).unlink()
    with pytest.raises(checker.CheckFailed, match="missing.*py3-none-any.whl"):
        checker.artifacts(tmp_path, VERSION)
    write_all(tmp_path)
    (tmp_path / "motif_pack_ko-0.0.1-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(checker.CheckFailed, match="exactly 2 files.*motif_pack_ko"):
        checker.artifacts(tmp_path, VERSION)


def test_a_tag_that_does_not_match_the_version_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert checker.main(["--dist", str(tmp_path), "--tag", "v9.9.9"]) == 1
    assert "does not match the package version" in capsys.readouterr().err


def test_versions_and_packs_that_disagree_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "version_problems", lambda: ["packs/x: has a [project] table"])
    assert checker.main(["--dist", str(tmp_path)]) == 1
    assert "versions and packs disagree:\n  packs/x: has a" in capsys.readouterr().err


def test_only_requirements_outside_the_project_come_from_the_index() -> None:
    assert checker.outside_requirements(META, "") == []
    assert checker.outside_requirements(META, "pdf") == ["pypdf[crypto]>=7.3.1,<8"]
    assert checker.outside_requirements(META, "viewer") == ["motif-viewer>=0.2,<0.3"]
    assert checker.outside_requirements(META, "all") == [
        "httpx2>=2,<3",
        "pypdf[crypto]>=7.3.1,<8",
    ]


def test_a_pack_may_fail_to_load_only_for_want_of_its_own_extra() -> None:
    hint = "ModuleNotFoundError: x: pip install 'motif-agent[pdf]'"
    report: dict[str, Any] = {"errors": {"ko": None, "pdf": hint, "dart": None}}
    assert checker.needs_extra(META, "pdf", "") and not checker.needs_extra(META, "pdf", "all")
    assert not checker.needs_extra(META, "ko", "")
    assert checker.load_problems(report, META, "") == []
    assert checker.load_problems(report, META, "pdf") == [f"pdf: {hint}"]
    report["errors"]["ko"] = "ImportError: no module named motif.packs._shared"
    assert checker.load_problems(report, META, "")[0].startswith("ko: ImportError")
    report["errors"] = {"dart": "ImportError: pip install 'motif-agent[pdf]'"}
    assert checker.load_problems(report, META, "") == [
        "dart: ImportError: pip install 'motif-agent[pdf]'"
    ]


def test_with_the_all_extra_installed_no_pack_may_fail_to_load() -> None:
    hint = "ModuleNotFoundError: x: pip install 'motif-agent[dart]'"
    report: dict[str, Any] = {"errors": {"ko": None, "dart": hint}}
    assert checker.load_problems(report, META, "all") == [f"dart: {hint}"]


def test_the_all_extra_holds_every_requirement_of_every_pack_extra() -> None:
    packs = workspace.pack_projects()
    assert checker.all_extra_problems(META, packs) == []
    extras = META["optional-dependencies"]
    trimmed = {**META, "optional-dependencies": {**extras, "all": ["pypdf[crypto]>=7.3.1,<8"]}}
    dropped = {**META, "optional-dependencies": {k: v for k, v in extras.items() if k != "ko"}}
    assert "the all extra leaves out 'httpx2>=2,<3' of the dart extra" in "\n".join(
        checker.all_extra_problems(trimmed, packs)
    )
    assert checker.all_extra_problems(dropped, packs) == [
        "pyproject.toml: pack ko has no extra of its own"
    ]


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
