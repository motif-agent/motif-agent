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
PACKS_META = checker.load_packs_meta()
VERSION = str(META["version"])
PACKS = workspace.pack_projects(ROOT)
REQUIRES_PACKS = pytest.mark.skipif(not PACKS, reason="no packs/ in this repository")
INFO = f"{checker.STEM}-{VERSION}.dist-info"
PACKS_INFO = f"{checker.PACKS_STEM}-{VERSION}.dist-info"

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
    return f"[console_scripts]\n{scripts}"


def packs_entry_points() -> str:
    packs = "".join(f"{p.name} = tystio.packs.{p.name}:pack\n" for p in PACKS)
    return f"[tystio.packs]\n{packs}"


def wheel_files(meta: dict[str, Any] | None = None) -> Files:
    files = {name: b"" for name in checker.wheel_files(ROOT)}
    files[f"{INFO}/METADATA"] = metadata(meta or META).encode()
    files[f"{INFO}/entry_points.txt"] = entry_points().encode()
    files[f"{INFO}/licenses/LICENSE"] = b"license"
    return files


def packs_wheel_files(meta: dict[str, Any] | None = None) -> Files:
    files = {name: b"" for name in checker.packs_wheel_files(ROOT)}
    files[f"{PACKS_INFO}/METADATA"] = metadata(meta or PACKS_META).encode()
    files[f"{PACKS_INFO}/entry_points.txt"] = packs_entry_points().encode()
    files[f"{PACKS_INFO}/licenses/LICENSE"] = b"license"
    return files


def write_wheel(dist: Path, files: Files, stem: str = checker.STEM) -> Path:
    path = dist / checker.file_names(VERSION, stem)[0]
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def write_sdist(
    dist: Path, names: list[str], links: tuple[str, ...] = (), stem: str = checker.STEM
) -> Path:
    path = dist / checker.file_names(VERSION, stem)[1]
    prefix = f"{stem}-{VERSION}/"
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
    write_wheel(dist, packs_wheel_files(), checker.PACKS_STEM)
    write_sdist(dist, checker.packs_sdist_files(ROOT), stem=checker.PACKS_STEM)


def test_the_core_wheel_holds_tystio_agent_alone() -> None:
    names = checker.wheel_files(ROOT)
    assert "tystio/agent/py.typed" in names
    assert all(name.startswith("tystio/agent/") for name in names)


@REQUIRES_PACKS
def test_the_packs_wheel_holds_every_pack_with_its_shared_code() -> None:
    names = checker.packs_wheel_files(ROOT)
    assert "tystio/packs/ko/py.typed" in names
    assert {name.split("/")[2] for name in names} == {*(p.name for p in PACKS), "_shared"}
    assert all(name.startswith("tystio/packs/") for name in names)


@REQUIRES_PACKS
def test_complete_wheels_and_sdists_pass(tmp_path: Path) -> None:
    write_all(tmp_path)
    built = checker.artifacts(tmp_path, VERSION)
    wheel, sdist = built[checker.STEM]
    packs_wheel, packs_sdist = built[checker.PACKS_STEM]
    checker.check_wheel(wheel, META, VERSION)
    checker.check_sdist(sdist, VERSION, checker.sdist_files(ROOT))
    checker.check_packs_wheel(packs_wheel, PACKS_META, VERSION)
    checker.check_sdist(packs_sdist, VERSION, checker.packs_sdist_files(ROOT), checker.PACKS_STEM)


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
        (without("tystio/agent/py.typed"), "missing source files"),
        (without("tystio/agent/sdk/execution/runtime.py"), "missing source files"),
        (adding("tystio/__init__.py"), "namespace packages without tystio/__init__.py"),
        (adding("tystio/packs/__init__.py"), "without tystio/packs/__init__.py"),
        (adding("tystio/packs/ko/number.py"), "outside tystio/agent/"),
        (adding("tests/project/test_project_packaging.py"), "outside tystio/agent/"),
        (adding("tystio/agent/notes.txt"), "not package sources"),
        (without_license, "LICENSE"),
    ],
)
def test_a_core_wheel_with_the_wrong_contents_fails(
    tmp_path: Path, change: Callable[[Files], None], message: str
) -> None:
    files = wheel_files()
    change(files)
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)


@REQUIRES_PACKS
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (without("tystio/packs/ko/py.typed"), "missing source files"),
        (without("tystio/packs/_shared/archive.py"), "missing source files"),
        (adding("tystio/packs/sw/number.py"), "outside tystio/packs/"),
        (adding("tystio/agent/py.typed"), "outside tystio/packs/"),
        (adding("tystio/packs/ko/notes.txt"), "not package sources"),
        (adding("tystio/packs/__init__.py"), "without tystio/packs/__init__.py"),
        (without_license, "LICENSE"),
    ],
)
def test_a_packs_wheel_with_the_wrong_contents_fails(
    tmp_path: Path, change: Callable[[Files], None], message: str
) -> None:
    files = packs_wheel_files()
    change(files)
    path = write_wheel(tmp_path, files, checker.PACKS_STEM)
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_packs_wheel(path, PACKS_META, VERSION)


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


@REQUIRES_PACKS
def test_a_packs_wheel_that_does_not_pin_the_core_fails(tmp_path: Path) -> None:
    files = packs_wheel_files({**PACKS_META, "dependencies": ["tystio-agent>=0.1"]})
    path = write_wheel(tmp_path, files, checker.PACKS_STEM)
    with pytest.raises(checker.CheckFailed, match="requires"):
        checker.check_packs_wheel(path, PACKS_META, VERSION)


def test_the_core_wheel_names_the_command_and_registers_no_pack(tmp_path: Path) -> None:
    files = wheel_files()
    files[f"{INFO}/entry_points.txt"] = b"[console_scripts]\n"
    with pytest.raises(checker.CheckFailed, match="console script"):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)
    files[f"{INFO}/entry_points.txt"] = (entry_points() + packs_entry_points()).encode()
    with pytest.raises(checker.CheckFailed, match="must declare exactly the packs \\[\\]"):
        checker.check_wheel(write_wheel(tmp_path, files), META, VERSION)


@REQUIRES_PACKS
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("ko = tystio.packs.ko:pack\n", ""),
        ("ko = tystio.packs.ko:pack\n", "ko = tystio.packs.kr:pack\n"),
        ("[tystio.packs]\n", "[tystio.packs]\nsw = tystio.packs.sw:pack\n"),
    ],
)
def test_the_packs_wheel_registers_exactly_the_packs(tmp_path: Path, old: str, new: str) -> None:
    files = packs_wheel_files()
    assert old in packs_entry_points()
    files[f"{PACKS_INFO}/entry_points.txt"] = packs_entry_points().replace(old, new).encode()
    path = write_wheel(tmp_path, files, checker.PACKS_STEM)
    with pytest.raises(checker.CheckFailed, match="must declare exactly the packs"):
        checker.check_packs_wheel(path, PACKS_META, VERSION)


def test_entry_point_groups_are_read_per_section() -> None:
    text = "[console_scripts]\ntystio-agent = a:b\n\n[tystio.packs]\n ko = tystio.packs.ko:pack \n"
    assert checker.entry_point_groups(text) == {
        "console_scripts": {"tystio-agent": "a:b"},
        "tystio.packs": {"ko": "tystio.packs.ko:pack"},
    }


@pytest.mark.parametrize(
    "missing",
    ["README.ko.md", "LICENSE", "tests/project/test_project_packaging.py"],
)
def test_a_core_sdist_without_its_files_fails(tmp_path: Path, missing: str) -> None:
    names = checker.sdist_files(ROOT)
    assert missing in names
    names.remove(missing)
    with pytest.raises(checker.CheckFailed, match="is missing"):
        checker.check_sdist(write_sdist(tmp_path, names), VERSION, checker.sdist_files(ROOT))


@REQUIRES_PACKS
@pytest.mark.parametrize(
    "missing",
    [
        "LICENSE",
        "conftest.py",
        "_shared/src/tystio/packs/_shared/archive.py",
        "_shared/tests/test_shared_archive.py",
        "language/ko/README.md",
        "language/ko/pyproject.toml",
        "language/ko/tests/test_ko_number.py",
        "language/ko/tests/shared/test_shared_dates.py",
        "integration/dart/src/tystio/packs/dart/transport.py",
        "format/xlsx/tests/shared/test_shared_checks.py",
    ],
)
def test_a_packs_sdist_without_its_files_fails(tmp_path: Path, missing: str) -> None:
    expected = checker.packs_sdist_files(ROOT)
    names = [name for name in expected if name != missing]
    assert len(names) == len(expected) - 1
    path = write_sdist(tmp_path, names, stem=checker.PACKS_STEM)
    with pytest.raises(checker.CheckFailed, match="is missing"):
        checker.check_sdist(path, VERSION, expected, checker.PACKS_STEM)


@REQUIRES_PACKS
def test_an_sdist_that_keeps_a_link_fails(tmp_path: Path) -> None:
    shared = "format/xlsx/tests/shared"
    expected = checker.packs_sdist_files(ROOT)
    names = [name for name in expected if not name.startswith(shared)]
    path = write_sdist(tmp_path, names, (shared,), checker.PACKS_STEM)
    with pytest.raises(checker.CheckFailed, match="must hold real files, not links"):
        checker.check_sdist(path, VERSION, expected, checker.PACKS_STEM)


@REQUIRES_PACKS
def test_dist_must_hold_exactly_the_two_wheels_and_sdists_of_one_version(tmp_path: Path) -> None:
    write_all(tmp_path)
    (tmp_path / checker.file_names(VERSION, checker.PACKS_STEM)[0]).unlink()
    with pytest.raises(checker.CheckFailed, match="missing.*tystio_packs.*py3-none-any.whl"):
        checker.artifacts(tmp_path, VERSION)
    write_all(tmp_path)
    (tmp_path / "motif_pack_ko-0.0.1-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(checker.CheckFailed, match="exactly 4 files.*motif_pack_ko"):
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


@REQUIRES_PACKS
def test_only_requirements_outside_the_project_come_from_the_index() -> None:
    assert checker.outside_requirements(META, PACKS_META, "") == []
    assert checker.outside_requirements(META, PACKS_META, "ko") == []
    pdf = checker.outside_requirements(META, PACKS_META, "pdf")
    assert pdf == ["pypdf[crypto]>=7.3.1,<8"]
    viewer = checker.outside_requirements(META, PACKS_META, "viewer")
    assert viewer == ["tystio-viewer>=0.3,<0.4"]
    assert checker.outside_requirements(META, PACKS_META, "all") == [
        "httpx2>=2,<3",
        "pypdf[crypto]>=7.3.1,<8",
    ]


def test_a_packs_extra_is_read_from_a_core_requirement() -> None:
    assert checker.packs_extra("tystio-packs[pdf]==1.0.0") == "pdf"
    assert checker.packs_extra("tystio-viewer>=0.3,<0.4") is None


@REQUIRES_PACKS
def test_a_pack_may_fail_to_load_only_for_want_of_its_own_extra() -> None:
    hint = "ModuleNotFoundError: x: pip install 'tystio-agent[pdf]'"
    report: dict[str, Any] = {"errors": {"ko": None, "pdf": hint, "dart": None}}
    assert checker.needs_extra(PACKS_META, "pdf", "ko")
    assert not checker.needs_extra(PACKS_META, "pdf", "all")
    assert not checker.needs_extra(PACKS_META, "ko", "ko")
    assert checker.load_problems(report, PACKS_META, "ko") == []
    assert checker.load_problems(report, PACKS_META, "pdf") == [f"pdf: {hint}"]
    report["errors"]["ko"] = "ImportError: no module named tystio.packs._shared"
    assert checker.load_problems(report, PACKS_META, "ko")[0].startswith("ko: ImportError")
    report["errors"] = {"dart": "ImportError: pip install 'tystio-agent[pdf]'"}
    assert checker.load_problems(report, PACKS_META, "ko") == [
        "dart: ImportError: pip install 'tystio-agent[pdf]'"
    ]


@REQUIRES_PACKS
def test_with_the_all_extra_installed_no_pack_may_fail_to_load() -> None:
    hint = "ModuleNotFoundError: x: pip install 'tystio-agent[dart]'"
    report: dict[str, Any] = {"errors": {"ko": None, "dart": hint}}
    assert checker.load_problems(report, PACKS_META, "all") == [f"dart: {hint}"]


@REQUIRES_PACKS
def test_every_pack_extra_reaches_the_packs_and_all_covers_them() -> None:
    packs = workspace.pack_projects()
    assert checker.all_extra_problems(META, PACKS_META, packs) == []
    extras = PACKS_META["optional-dependencies"]
    trimmed = {
        **PACKS_META,
        "optional-dependencies": {**extras, "all": ["pypdf[crypto]>=7.3.1,<8"]},
    }
    dropped = {
        **PACKS_META,
        "optional-dependencies": {k: v for k, v in extras.items() if k != "ko"},
    }
    assert "the all extra leaves out 'httpx2>=2,<3' of the dart extra" in "\n".join(
        checker.all_extra_problems(META, trimmed, packs)
    )
    assert checker.all_extra_problems(META, dropped, packs) == [
        "packs/pyproject.toml: pack ko has no extra of its own"
    ]
    core_extras = META["optional-dependencies"]
    loose = {**META, "optional-dependencies": {**core_extras, "ko": ["tystio-packs[ko]>=0.1"]}}
    assert checker.all_extra_problems(loose, PACKS_META, packs) == [
        f"pyproject.toml: the ko extra must be ['tystio-packs[ko]=={VERSION}']"
    ]
    bare = {**META, "optional-dependencies": {**core_extras, "all": []}}
    assert checker.all_extra_problems(bare, PACKS_META, packs) == [
        f"pyproject.toml: the all extra must be ['tystio-packs[all]=={VERSION}']"
    ]


def test_requirements_compare_regardless_of_specifier_order() -> None:
    assert checker._normalized("tystio-viewer<0.2,>=0.1") == checker._normalized(
        "tystio-viewer >= 0.1, < 0.2"
    )
    assert checker._normalized("A>=1") != checker._normalized("a>=2")


def test_only_import_errors_with_an_install_hint_count_as_missing_extras() -> None:
    hint = "ImportError: x: package is not installed; pip install 'tystio-agent[sql]'"
    assert checker._missing_extra(hint)
    assert not checker._missing_extra("ModuleNotFoundError: No module named 'sqlglot'")
    assert not checker._missing_extra("TypeError: pip install 'tystio-agent[sql]'")
