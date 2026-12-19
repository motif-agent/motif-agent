import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import test_pack
import workspace

REQUIRES_PACKS = pytest.mark.skipif(
    not workspace.pack_projects(Path(__file__).resolve().parents[2]),
    reason="no packs/ in this repository",
)

ROOT = Path(__file__).resolve().parents[2]


def test_the_test_tools_come_from_the_dev_group() -> None:
    tools = test_pack.test_tools(ROOT)
    assert [tool.split(">")[0] for tool in tools] == [
        "pytest",
        "pytest-asyncio",
        "pytest-cov",
        "hypothesis",
    ]


@REQUIRES_PACKS
def test_a_pack_is_found_by_name_and_an_unknown_one_is_refused() -> None:
    assert test_pack.find("ko", ROOT).directory == ROOT / "packs" / "language" / "ko"
    with pytest.raises(SystemExit, match="no pack 'sw'; choose one of finance, .*hwpx"):
        test_pack.find("sw", ROOT)


@REQUIRES_PACKS
def test_the_list_is_the_json_matrix_for_ci(capsys: pytest.CaptureFixture[str]) -> None:
    assert test_pack.main(["--list"]) == 0
    names = [project.name for project in workspace.pack_projects(ROOT)]
    assert json.loads(capsys.readouterr().out) == names
    assert "ko" in names and "dart" in names


@REQUIRES_PACKS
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
        assert finder.find_spec("tystio.packs.ko.number") is None
        assert finder.find_spec("tystio.agent") is None
        with pytest.raises(ImportError, match="does not list kr in \\[tool.tystio\\] packs"):
            finder.find_spec("tystio.packs.kr")
    finally:
        sys.meta_path[:] = [item for item in sys.meta_path if not isinstance(item, guard)]


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("MIT", True),
        ("Apache-2.0 OR BSD-3-Clause", True),
        ("MPL-2.0 AND (Apache-2.0 OR MIT)", True),
        ("GPL-3.0-only OR MIT", True),
        ("Apache-2.0 WITH LLVM-exception", True),
        ("LGPL-3.0-only", False),
        ("MIT AND GPL-2.0-only", False),
        ("(MIT", False),
        ("MIT OR", False),
        ("MIT BSD-3-Clause", False),
        ("", False),
    ],
)
def test_a_license_is_permitted_only_when_permissive_terms_meet_it(
    expression: str, *, expected: bool
) -> None:
    assert test_pack.permitted(expression) is expected


def test_a_license_is_read_from_the_expression_then_classifiers_then_the_text() -> None:
    def metadata(expression: str = "", classifiers: tuple[str, ...] = (), text: str = "") -> Any:
        return {"expression": expression, "classifiers": list(classifiers), "license": text}

    assert test_pack.license_of("a", metadata("MIT", ("GNU GPL",))) == "MIT"
    both = ("MIT License", "Apache Software License")
    assert test_pack.license_of("a", metadata(classifiers=both)) == "Apache-2.0 AND MIT"
    assert (
        test_pack.license_of("a", metadata(classifiers=("GNU GPL",), text="MIT License")) == "MIT"
    )
    assert test_pack.license_of("a", metadata(text="BSD-2-Clause")) == "BSD-2-Clause"
    assert test_pack.license_of("a", metadata(text="Proprietary")) is None
    assert test_pack.license_of("a", metadata()) is None


def test_a_dependency_without_a_permissive_license_fails_the_pack(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = {
        "good": {"expression": "MIT", "classifiers": [], "license": ""},
        "copyleft": {"expression": "LGPL-3.0-only", "classifiers": [], "license": ""},
        "silent": {"expression": "", "classifiers": [], "license": ""},
    }
    problems = test_pack.license_problems(found)
    assert problems[0].startswith("copyleft: LGPL-3.0-only is not one of 0BSD, Apache-2.0")
    assert problems[1:] == ["silent: no license in its metadata; read it and add it to REVIEWED"]
    monkeypatch.setitem(test_pack.REVIEWED, "silent", "MIT")
    assert len(test_pack.license_problems(found)) == 1


def test_the_licenses_follow_the_requirements_of_the_pack_extra() -> None:
    script = test_pack.DEPENDENCY_LICENSES
    pdf = json.loads(
        subprocess.run(
            [sys.executable, "-c", script, "pdf"], check=True, capture_output=True, text=True
        ).stdout
    )
    assert {"tystio-agent", "pypdf", "cryptography"} <= set(pdf)
    assert "httpx2" not in pdf
    assert "tystio-viewer" not in pdf
    assert test_pack.license_problems(pdf) == []
