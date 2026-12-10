import json
from pathlib import Path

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
    with pytest.raises(SystemExit, match="no pack 'ja'; choose one of finance, .*hwpx"):
        test_pack.find("ja", ROOT)


def test_the_list_is_the_json_matrix_for_ci(capsys: pytest.CaptureFixture[str]) -> None:
    assert test_pack.main(["--list"]) == 0
    names = [project.name for project in workspace.pack_projects(ROOT)]
    assert json.loads(capsys.readouterr().out) == names
    assert "ko" in names and "dart" in names
