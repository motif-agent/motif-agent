import importlib.util
import os
from pathlib import Path
from types import ModuleType

import pytest

import workspace

REQUIRES_PACKS = pytest.mark.skipif(
    not workspace.pack_projects(Path(__file__).resolve().parents[2]),
    reason="no packs/ in this repository",
)

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_shared", ROOT / "scripts" / "check_shared.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


@REQUIRES_PACKS
def test_the_repository_passes() -> None:
    projects = checker.pack_projects(ROOT)
    assert [problem for project in projects for problem in checker.problems(project, ROOT)] == []
    assert sorted(p.name for p in projects if checker.declared(p)) == [
        "cn",
        "dart",
        "docx",
        "ecos",
        "en",
        "finance",
        "hwpx",
        "ja",
        "jp",
        "ko",
        "kosis",
        "kr",
        "pdf",
        "pptx",
        "us",
        "xlsx",
        "zh",
    ]


def fake_pack(tmp_path: Path, setting: str) -> Path:
    shared = tmp_path / "packs" / "_shared"
    (shared / "src" / "tystio" / "packs" / "_shared").mkdir(parents=True)
    (shared / "tests").mkdir()
    pack = tmp_path / "packs" / "language" / "xx"
    (pack / "src" / "tystio" / "packs" / "xx").mkdir(parents=True)
    (pack / "tests").mkdir()
    (pack / "pyproject.toml").write_text(f"[tool.tystio]\n{setting}\n", "utf-8")
    return pack


def found(tmp_path: Path) -> list[str]:
    return [
        p
        for project in checker.pack_projects(tmp_path)
        for p in checker.problems(project, tmp_path)
    ]


def test_missing_links_are_reported_and_link_creates_relative_ones(tmp_path: Path) -> None:
    pack = fake_pack(tmp_path, "shared = true")
    assert [p.split(": ")[1] for p in found(tmp_path)] == [
        "must be a link to packs/_shared/tests; run --link",
    ]
    for project in checker.pack_projects(tmp_path):
        checker.link(project, tmp_path)
    assert found(tmp_path) == []
    helpers = pack / "tests/shared"
    assert helpers.is_symlink() and not os.path.isabs(os.readlink(helpers))
    assert not (pack / "src/tystio/packs/xx/_shared").exists()


def test_a_pack_copy_of_the_shared_code_and_an_undeclared_link_fail(tmp_path: Path) -> None:
    pack = fake_pack(tmp_path, "shared = true")
    (pack / "src/tystio/packs/xx/_shared").mkdir()
    for project in checker.pack_projects(tmp_path):
        checker.link(project, tmp_path)
    assert found(tmp_path) == [
        "packs/language/xx/src/tystio/packs/xx/_shared: shared code lives once in "
        "tystio.packs._shared; remove the pack's own copy or link"
    ]
    (pack / "src/tystio/packs/xx/_shared").rmdir()
    (pack / "pyproject.toml").write_text("[tool.tystio]\n", "utf-8")
    assert any("does not set [tool.tystio] shared" in p for p in found(tmp_path))


@REQUIRES_PACKS
def test_the_pack_checks_scan_the_shared_code_once_beside_every_pack() -> None:
    import workspace

    folders = workspace.pack_code(ROOT)
    shared = ROOT / "packs" / "_shared" / "src" / "tystio" / "packs" / "_shared"
    assert folders[-1] == shared
    assert folders[:-1] == tuple(source for _, source in workspace.pack_sources(ROOT))
    assert not any(
        "_shared" in path.parts for folder in folders[:-1] for path in folder.rglob("*.py")
    )
