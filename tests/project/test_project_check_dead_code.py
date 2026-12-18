from pathlib import Path

import check_dead_code as checker

ROOT = Path(__file__).resolve().parents[2]


def test_the_core_source_is_scanned_here_and_the_installed_core_elsewhere(tmp_path: Path) -> None:
    (tmp_path / "packs").mkdir()
    core, *own = checker.code_paths(tmp_path)
    assert Path(core).is_absolute() and Path(core).name == "agent" and own == ["packs"]
    (tmp_path / "src").mkdir()
    assert checker.code_paths(tmp_path) == ["src", "packs"]


def test_only_findings_in_this_repository_are_reported() -> None:
    report = (
        "packs/a.py:3: unused variable 'x' (60% confidence)\n"
        "/venv/site-packages/motif/agent/b.py:9: unused method 'y' (60% confidence)\n"
        ".venv/lib/site-packages/motif/agent/c.py:1: unused function 'z' (60% confidence)\n"
    )
    assert checker.own_findings(report) == ["packs/a.py:3: unused variable 'x' (60% confidence)"]


def test_the_repository_passes() -> None:
    assert checker.main([]) == 0


def test_an_ignored_name_covers_its_findings_and_one_that_covers_none_is_reported() -> None:
    findings = [
        "packs/a.py:3: unused variable 'amt' (60% confidence)",
        "packs/a.py:4: unused variable 'calls_x' (60% confidence)",
        "packs/a.py:5: unused function 'left' (60% confidence)",
    ]
    left, stale = checker.judged(findings, ("amt", "calls_*", "gone"))
    assert left == ["packs/a.py:5: unused function 'left' (60% confidence)"]
    assert stale == [
        "pyproject.toml: [tool.vulture] ignore_names lists 'gone', which no finding needs; "
        "remove it"
    ]


def test_the_ignored_names_come_from_the_root_pyproject() -> None:
    assert "pytestmark" in checker.ignored_names()
