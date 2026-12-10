import io
import tarfile
import zipfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import check_dist as checker

ROOT = Path(__file__).resolve().parents[2]
FOUND = checker.distributions()
CORE = FOUND[0]
PACKS = {str(item.pack): item for item in FOUND[1:]}
VERSION = str(CORE.meta["version"])

Files = dict[str, bytes]


def info(distribution: checker.Distribution) -> str:
    return f"{distribution.stem}-{VERSION}.dist-info"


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


def entry_points(distribution: checker.Distribution) -> str:
    if distribution.pack is None:
        scripts = "".join(f"{n} = {t}\n" for n, t in distribution.meta["scripts"].items())
        return f"[console_scripts]\n{scripts}"
    return f"[motif.packs]\n{distribution.pack} = motif.packs.{distribution.pack}:pack\n"


def wheel_files(distribution: checker.Distribution, meta: dict[str, Any] | None = None) -> Files:
    files = {name: b"" for name in checker.source_files(distribution)}
    files[f"{info(distribution)}/METADATA"] = metadata(meta or distribution.meta).encode()
    files[f"{info(distribution)}/entry_points.txt"] = entry_points(distribution).encode()
    files[f"{info(distribution)}/licenses/LICENSE"] = b"license"
    return files


def write_wheel(dist: Path, distribution: checker.Distribution, files: Files) -> Path:
    path = dist / checker.file_names(distribution, VERSION)[0]
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def sdist_names(distribution: checker.Distribution) -> list[str]:
    required = (
        checker.CORE_SDIST_REQUIRED if distribution.pack is None else checker.PACK_SDIST_REQUIRED
    )
    sources = [f"src/{name}" for name in checker.source_files(distribution)]
    tests = [
        path.relative_to(distribution.directory).as_posix()
        for path in checker.files_under(distribution.directory / "tests")
        if path.name.startswith("test_") and path.suffix == ".py"
    ]
    return [*required, *sources, *tests]


def write_sdist(dist: Path, distribution: checker.Distribution, names: list[str]) -> Path:
    path = dist / checker.file_names(distribution, VERSION)[1]
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            archive.addfile(tarfile.TarInfo(f"{distribution.stem}-{VERSION}/{name}"), io.BytesIO())
    return path


def write_all(dist: Path) -> None:
    for distribution in FOUND:
        write_wheel(dist, distribution, wheel_files(distribution))
        write_sdist(dist, distribution, sdist_names(distribution))


def test_the_workspace_has_the_core_and_the_packs() -> None:
    assert CORE.name == "motif-agent" and CORE.package_prefix == "motif/agent/"
    assert sorted(PACKS) == [
        "antimoneylaundering",
        "business",
        "cn",
        "dart",
        "docx",
        "ecos",
        "en",
        "finance",
        "hwpx",
        "iso20022",
        "ja",
        "jp",
        "ko",
        "kosis",
        "kr",
        "pdf",
        "pptx",
        "privacy",
        "us",
        "xlsx",
        "zh",
    ]
    assert PACKS["ko"].stem == "motif_pack_ko"
    assert PACKS["ko"].package_prefix == "motif/packs/ko/"
    assert all(not name.startswith("motif/packs/") for name in checker.source_files(CORE))


def test_complete_wheels_and_sdists_of_every_distribution_pass(tmp_path: Path) -> None:
    write_all(tmp_path)
    files = checker.artifacts(tmp_path, VERSION, FOUND)
    assert len(files) == len(FOUND)
    for distribution in FOUND:
        wheel, sdist = files[distribution.name]
        checker.check_wheel(wheel, distribution, VERSION)
        checker.check_sdist(sdist, distribution, VERSION)


def without(name: str) -> Callable[[Files], None]:
    def remove(files: Files) -> None:
        del files[name]

    return remove


def adding(name: str) -> Callable[[Files], None]:
    return lambda files: files.update({name: b""})


def without_license(files: Files) -> None:
    del files[next(name for name in files if name.endswith("/licenses/LICENSE"))]


@pytest.mark.parametrize(
    ("pack", "change", "message"),
    [
        (None, without("motif/agent/py.typed"), "missing source files"),
        (None, without("motif/agent/sdk/execution/runtime.py"), "missing source files"),
        (None, adding("motif/__init__.py"), "namespace packages without motif/__init__.py"),
        (None, adding("motif/packs/__init__.py"), "without motif/packs/__init__.py"),
        (None, adding("motif/packs/ko/number.py"), "outside motif/agent/"),
        (None, adding("tests/project/test_project_packaging.py"), "outside motif/agent/"),
        (None, adding("motif/agent/notes.txt"), "not package sources"),
        (None, without_license, "LICENSE"),
        ("dart", without_license, "LICENSE"),
        ("ko", without("motif/packs/ko/py.typed"), "missing source files"),
        ("ko", adding("motif/packs/kr/patterns.py"), "outside motif/packs/ko/"),
        ("ko", adding("motif/agent/app/pack.py"), "outside motif/packs/ko/"),
        ("ko", adding("motif/packs/__init__.py"), "namespace packages"),
    ],
)
def test_a_wheel_with_the_wrong_contents_fails(
    tmp_path: Path, pack: str | None, change: Callable[[Files], None], message: str
) -> None:
    distribution = CORE if pack is None else PACKS[pack]
    files = wheel_files(distribution)
    change(files)
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, distribution, files), distribution, VERSION)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"version": "9.9.9"}, "Version"),
        ({"license": "MIT"}, "License-Expression"),
        ({"dependencies": []}, "requires"),
        ({"optional-dependencies": {"sql": ["sqlglot"]}}, "extras"),
    ],
)
def test_a_wheel_whose_metadata_drifts_from_pyproject_fails(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    files = wheel_files(CORE, {**CORE.meta, **change})
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, CORE, files), CORE, VERSION)


@pytest.mark.parametrize(
    ("pack", "text", "message"),
    [
        (None, "[console_scripts]\n", "console script"),
        (None, "[motif.packs]\nko = motif.packs.ko:pack\n", "must not declare packs"),
        ("ko", "", "only its own pack"),
        ("ko", "[motif.packs]\nko = motif.packs.ko:pack\nkr = x:pack\n", "only its own pack"),
        ("ko", "[motif.packs]\nko = motif.packs.kr:pack\n", "only its own pack"),
    ],
)
def test_entry_points_name_only_the_wheels_own_pack(
    tmp_path: Path, pack: str | None, text: str, message: str
) -> None:
    distribution = CORE if pack is None else PACKS[pack]
    files = wheel_files(distribution)
    files[f"{info(distribution)}/entry_points.txt"] = text.encode()
    with pytest.raises(checker.CheckFailed, match=message):
        checker.check_wheel(write_wheel(tmp_path, distribution, files), distribution, VERSION)


def test_entry_point_groups_are_read_per_section() -> None:
    text = "[console_scripts]\nmotif-agent = a:b\n\n[motif.packs]\n ko = motif.packs.ko:pack \n"
    assert checker.entry_point_groups(text) == {
        "console_scripts": {"motif-agent": "a:b"},
        "motif.packs": {"ko": "motif.packs.ko:pack"},
    }


@pytest.mark.parametrize(
    ("pack", "missing"),
    [
        (None, "README.ko.md"),
        (None, "LICENSE"),
        (None, "tests/project/test_project_packaging.py"),
        ("ko", "README.md"),
        ("ko", "tests/test_ko_number.py"),
        ("dart", "src/motif/packs/dart/transport.py"),
    ],
)
def test_an_sdist_without_its_files_fails(tmp_path: Path, pack: str | None, missing: str) -> None:
    distribution = CORE if pack is None else PACKS[pack]
    names = [name for name in sdist_names(distribution) if name != missing]
    with pytest.raises(checker.CheckFailed, match="is missing"):
        checker.check_sdist(write_sdist(tmp_path, distribution, names), distribution, VERSION)


def test_an_sdist_without_tests_fails(tmp_path: Path) -> None:
    bare = replace(PACKS["ko"], directory=tmp_path / "bare")
    (tmp_path / "bare" / "src").mkdir(parents=True)
    with pytest.raises(checker.CheckFailed, match="its tests"):
        names = list(checker.PACK_SDIST_REQUIRED)
        checker.check_sdist(write_sdist(tmp_path, bare, names), bare, VERSION)


def test_a_pack_sdist_with_another_packs_sources_fails(tmp_path: Path) -> None:
    names = [*sdist_names(PACKS["ko"]), "src/motif/packs/kr/patterns.py"]
    with pytest.raises(checker.CheckFailed, match="sources of another distribution"):
        checker.check_sdist(write_sdist(tmp_path, PACKS["ko"], names), PACKS["ko"], VERSION)


def test_dist_must_hold_exactly_two_files_per_distribution_of_one_version(tmp_path: Path) -> None:
    write_all(tmp_path)
    (tmp_path / checker.file_names(PACKS["ko"], VERSION)[0]).unlink()
    with pytest.raises(checker.CheckFailed, match="motif_pack_ko"):
        checker.artifacts(tmp_path, VERSION, FOUND)
    write_all(tmp_path)
    (tmp_path / "motif_pack_ko-0.0.1-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(checker.CheckFailed, match=f"exactly {2 * len(FOUND)} files"):
        checker.artifacts(tmp_path, VERSION, FOUND)


def test_a_tag_that_does_not_match_the_version_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert checker.main(["--dist", str(tmp_path), "--tag", "v9.9.9"]) == 1
    assert "does not match the package version" in capsys.readouterr().err


def test_versions_and_pins_that_disagree_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "version_problems", lambda: ["packs/x: version 0.1 differs"])
    assert checker.main(["--dist", str(tmp_path)]) == 1
    assert "versions and pins disagree:\n  packs/x: version 0.1 differs" in capsys.readouterr().err


def test_an_extra_selects_the_core_and_its_packs() -> None:
    assert [item.name for item in checker.selected("", FOUND)] == ["motif-agent"]
    assert [item.name for item in checker.selected("ko", FOUND)] == ["motif-agent", "motif-pack-ko"]
    assert len(checker.selected("all", FOUND)) == len(FOUND)


def test_only_requirements_outside_the_project_come_from_the_index() -> None:
    assert checker.outside_requirements(FOUND) == [
        "httpx2>=2,<3",
        "motif-viewer>=0.2,<0.3",
        "pypdf[crypto]>=7.3.1,<8",
    ]
    assert checker.outside_requirements([PACKS["ko"]]) == []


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
