import re
import subprocess
import sys
import tomllib
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRIBUTING = ROOT / "CONTRIBUTING.ko.md"
CHECKERS = (
    "check_naming",
    "check_boundary",
    "check_shared",
    "check_style",
    "check_rules",
    "check_shape",
    "check_wording",
    "check_dead_code",
    "check_dist",
)
RULE_TABLE_HEADER = "| 코드 | 대상 | 실패 조건 |"
RUFF_HEADING = "### 14.2 ruff (`pyproject.toml`)"
RUFF_SCOPES = {
    "core": "src/motif/agent/module.py",
    "pack": "packs/group/name/src/motif/packs/name/module.py",
    "tests": "tests/module.py",
    "pack tests": "packs/group/name/tests/module.py",
    "scripts": "scripts/module.py",
}
BASELINE_CODES = frozenset({"PLR0917", "FBT001"})
PRINTING_FILES = "- `print`를 쓸 수 있는 코어 파일:"
CODE = re.compile(r"`([A-Z]+[0-9]*)`")


def section(heading_part: str) -> str:
    text = CONTRIBUTING.read_text("utf-8")
    start = next(
        index
        for index, line in enumerate(text.splitlines(keepends=True))
        if line.startswith("### ") and heading_part in line
    )
    lines = text.splitlines()[start + 1 :]
    end = next(
        (index for index, line in enumerate(lines) if line.startswith(("## ", "### "))),
        len(lines),
    )
    return "\n".join(lines[:end])


def table_after(text: str, header: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(header)
    end = next(
        (index for index in range(start, len(lines)) if not lines[index].startswith("|")),
        len(lines),
    )
    return lines[start:end]


def printed_table(checker: str) -> list[str]:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / f"{checker}.py"), "--table"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip().splitlines()


@pytest.mark.parametrize("checker", CHECKERS)
def test_the_section_holds_exactly_the_table_the_checker_prints(checker: str) -> None:
    printed = printed_table(checker)
    assert printed[0] == RULE_TABLE_HEADER
    assert len(printed) > 2
    written = table_after(section(f"`scripts/{checker}.py`"), RULE_TABLE_HEADER)
    assert written == printed, f"run scripts/{checker}.py --table and paste it into section 14"


def test_every_rule_code_names_one_rule() -> None:
    codes = [line.split("|")[1].strip() for c in CHECKERS for line in printed_table(c)[2:]]
    assert len(codes) == len(set(codes))


def ruff_settings() -> dict[str, Any]:
    lint: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"][
        "ruff"
    ]["lint"]
    return lint


def ignores(scope: str, code: str) -> bool:
    lint = ruff_settings()
    patterns = lint["per-file-ignores"]
    assert isinstance(patterns, dict)
    return any(
        code in codes
        for pattern, codes in patterns.items()
        if "*" in pattern and fnmatch(RUFF_SCOPES[scope], pattern)
    )


def core_files_excusing(code: str) -> list[str]:
    patterns = ruff_settings()["per-file-ignores"]
    assert isinstance(patterns, dict)
    return sorted(
        pattern
        for pattern, codes in patterns.items()
        if pattern.startswith("src/") and "*" not in pattern and code in codes
    )


def core_cell(code: str) -> str:
    if ignores("core", code):
        return "-"
    excused = core_files_excusing(code)
    if not excused:
        return "○"
    if code in BASELINE_CODES:
        return "기준선"
    return f"○(아래 {len(excused)}개 파일 제외)"


def suite_cell(code: str) -> str:
    applies = (not ignores("tests", code), not ignores("pack tests", code))
    return {(True, True): "○", (False, True): "팩 tests만 ○", (False, False): "-"}[applies]


def expected_cells(code: str) -> list[str]:
    return [
        core_cell(code),
        "-" if ignores("pack", code) else "○",
        suite_cell(code),
        "-" if ignores("scripts", code) else "○",
    ]


def ruff_rows() -> list[list[str]]:
    lines = table_after(
        section(RUFF_HEADING),
        "| 규칙 | 뜻 | 코어 `src` | 팩 소스 | `tests`, 팩 tests | `scripts` |",
    )
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]


def test_the_ruff_table_lists_exactly_the_selected_rules() -> None:
    listed = [code for row in ruff_rows() for code in CODE.findall(row[0])]
    selected = ruff_settings()["select"]
    assert isinstance(selected, list)
    assert sorted(listed) == sorted(selected)


def test_the_ruff_table_says_where_each_rule_applies() -> None:
    wrong = [
        f"{code}: {row[2:]} != {expected_cells(code)}"
        for row in ruff_rows()
        for code in CODE.findall(row[0])
        if row[2:] != expected_cells(code)
    ]
    assert wrong == []


def test_the_ruff_table_names_every_ignored_rule() -> None:
    ignored = ruff_settings()["ignore"]
    assert isinstance(ignored, list)
    meanings = " ".join(row[1] for row in ruff_rows())
    assert [code for code in ignored if f"`{code}`" not in meanings] == []


def test_the_ruff_section_names_the_core_files_that_may_print() -> None:
    line = next(
        line for line in section(RUFF_HEADING).splitlines() if line.startswith(PRINTING_FILES)
    )
    named = sorted(f"src/motif/agent/{path}" for path in re.findall(r"`([^`]+\.py)`", line))
    assert named == core_files_excusing("T20")
