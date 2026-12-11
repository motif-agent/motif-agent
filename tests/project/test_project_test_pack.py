import json
import sys
from pathlib import Path
from typing import Any

import pytest

import test_pack
import workspace

ROOT = Path(__file__).resolve().parents[2]


def test_the_test_tools_come_from_the_dev_group() -> None:
    tools = test_pack.test_tools(ROOT)
    assert [tool.split(">")[0] for tool in tools] == [
        "pytest",
        "pytest-asyncio",
        "pytest-cov",
        "hypothesis",
    ]


def test_a_pack_is_found_by_name_and_an_unknown_one_is_refused() -> None:
    assert test_pack.find("ko", ROOT).directory == ROOT / "packs" / "language" / "ko"
    with pytest.raises(SystemExit, match="no pack 'sw'; choose one of finance, .*hwpx"):
        test_pack.find("sw", ROOT)


def test_the_list_is_the_json_matrix_for_ci(capsys: pytest.CaptureFixture[str]) -> None:
    assert test_pack.main(["--list"]) == 0
    names = [project.name for project in workspace.pack_projects(ROOT)]
    assert json.loads(capsys.readouterr().out) == names
    assert "ko" in names and "dart" in names


def test_a_pack_is_tested_with_only_its_own_extra_and_the_other_packs_refused() -> None:
    names = [project.name for project in workspace.pack_projects(ROOT)]
    ko = test_pack.plan(test_pack.find("ko", ROOT), ROOT)
    assert ko == {
        "allowed": ["_shared", "ko"],
        "others": sorted(set(names) - {"ko"}),
        "foreign": ["httpx2", "pypdf"],
    }
    assert test_pack.plan(test_pack.find("pdf", ROOT), ROOT)["foreign"] == ["httpx2"]
    assert test_pack.plan(test_pack.find("dart", ROOT), ROOT)["foreign"] == ["pypdf"]
    assert test_pack.plan(test_pack.find("business", ROOT), ROOT)["allowed"] == ["business"]


def test_the_guard_refuses_a_pack_outside_the_allowed_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(test_pack.ALLOWED, "ko")
    namespace: dict[str, Any] = {}
    exec(compile(test_pack.GUARD_PLUGIN, f"{test_pack.GUARD}.py", "exec"), namespace)
    guard = namespace["RefuseOtherPacks"]
    try:
        assert any(isinstance(finder, guard) for finder in sys.meta_path)
        finder = guard()
        assert finder.find_spec("motif.packs.ko.number") is None
        assert finder.find_spec("motif.agent") is None
        with pytest.raises(ImportError, match="does not list kr in \\[tool.motif\\] packs"):
            finder.find_spec("motif.packs.kr")
    finally:
        sys.meta_path[:] = [item for item in sys.meta_path if not isinstance(item, guard)]
