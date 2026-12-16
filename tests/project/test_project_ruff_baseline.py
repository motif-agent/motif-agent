import json
import os
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASELINE_CODES = frozenset({"PLR0917", "FBT001"})
COUNTS = Path(__file__).with_name("ruff_baseline.json")
UPDATE = "MOTIF_UPDATE_RUFF_BASELINE"
BASE = "MOTIF_RUFF_BASELINE_BASE"


def excused() -> dict[str, list[str]]:
    lint = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["ruff"]["lint"]
    return {
        path: sorted(BASELINE_CODES & set(codes))
        for path, codes in lint["per-file-ignores"].items()
        if path.startswith("src/") and "*" not in path and BASELINE_CODES & set(codes)
    }


def found(paths: list[str]) -> dict[str, dict[str, int]]:
    report = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--isolated",
            "--select",
            ",".join(sorted(BASELINE_CODES)),
            "--config",
            "lint.pylint.max-positional-args=4",
            "--output-format",
            "json",
            *paths,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    counted = Counter(
        (Path(item["filename"]).resolve().relative_to(ROOT).as_posix(), item["code"])
        for item in json.loads(report)
    )
    totals: dict[str, dict[str, int]] = {}
    for (path, code), count in sorted(counted.items()):
        totals.setdefault(path, {})[code] = count
    return totals


def test_the_recorded_counts_cover_exactly_the_excused_files() -> None:
    recorded = json.loads(COUNTS.read_text("utf-8"))
    assert {path: sorted(codes) for path, codes in recorded.items()} == excused()


def test_an_excused_file_keeps_exactly_its_recorded_violations() -> None:
    entries = excused()
    assert entries
    actual = found(sorted(entries))
    if UPDATE in os.environ:
        COUNTS.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n", "utf-8")
    recorded = json.loads(COUNTS.read_text("utf-8"))
    grown = [
        f"{path}: {code}: {recorded.get(path, {}).get(code, 0)} -> {count}"
        for path, codes in actual.items()
        for code, count in codes.items()
        if count > recorded.get(path, {}).get(code, 0)
    ]
    assert grown == [], "a new violation may not ride the file's existing exception"
    shrunk = [
        f"{path}: {code}: {count} -> {actual.get(path, {}).get(code, 0)}"
        for path, codes in recorded.items()
        for code, count in codes.items()
        if actual.get(path, {}).get(code, 0) < count
    ]
    assert shrunk == [], (
        f"lower the count with {UPDATE}=1, and drop the file from per-file-ignores at zero"
    )


def pairs(counts: dict[str, dict[str, int]]) -> set[tuple[str, str]]:
    return {(path, code) for path, codes in counts.items() for code in codes}


def test_the_baseline_takes_no_file_or_rule_the_base_revision_lacks() -> None:
    base = os.environ.get(BASE)
    if not base:
        pytest.skip(f"set {BASE} to a revision such as origin/main to compare with it")
    shown = subprocess.run(
        ["git", "show", f"{base}:{COUNTS.relative_to(ROOT).as_posix()}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    added = pairs(json.loads(COUNTS.read_text("utf-8"))) - pairs(json.loads(shown))
    assert sorted(added) == [], "the baseline only shrinks; a new file meets every rule at once"
