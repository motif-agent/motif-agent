import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_rules", ROOT / "scripts" / "check_rules.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()

GOOD = """\"\"\"Rules.\"\"\"

from datetime import date

from tystio.packs.xx._rules import Effective, Rule

START = date(2026, 1, 1)
RULES = (
    Rule(id="first_rule", term="용어", source="어느 법 제3조제1항", effective=Effective()),
)
"""


def fake_pack(tmp_path: Path, rules: str, tests: str = 'RULE = "first_rule"\n') -> Path:
    pack = tmp_path / "packs" / "governance" / "xx"
    year = pack / "src" / "tystio" / "packs" / "xx" / "_rules" / "y2026"
    year.mkdir(parents=True)
    (year.parent / "__init__.py").write_text('"""Shapes."""\n', "utf-8")
    (year / "__init__.py").write_text('"""Rules in force through 2026."""\n', "utf-8")
    (year / "topic.py").write_text(rules, "utf-8")
    (pack / "tests").mkdir()
    (pack / "tests" / "test_xx_topic.py").write_text(tests, "utf-8")
    (pack / "pyproject.toml").write_text("", "utf-8")
    return pack


def found(tmp_path: Path) -> list[str]:
    return [
        problem.split(": ", 1)[1]
        for project in checker.pack_projects(tmp_path)
        for problem in checker.problems(project, tmp_path)
    ]


def test_the_repository_passes() -> None:
    projects = checker.pack_projects(ROOT)
    assert [p for project in projects for p in checker.problems(project, ROOT)] == []
    assert checker.main([]) == 0


def test_well_formed_rule_data_passes_and_packs_without_rules_are_skipped(tmp_path: Path) -> None:
    fake_pack(tmp_path, GOOD)
    plain = tmp_path / "packs" / "language" / "yy"
    (plain / "src" / "tystio" / "packs" / "yy").mkdir(parents=True)
    (plain / "pyproject.toml").write_text("", "utf-8")
    assert found(tmp_path) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            ("START = date", "def start():\n    return 1\n\n\nSTART = date"),
            "rule modules hold data only, not FunctionDef",
        ),
        (("START = date(2026, 1, 1)", "START = 1 if True else 2"), "rule modules hold no IfExp"),
        (("START = date(2026, 1, 1)", "START = 1 > 2"), "rule modules hold no Compare"),
        (
            ("START = date(2026, 1, 1)", "START = tuple(x for x in ())"),
            "rule modules hold no GeneratorExp",
        ),
        (
            ("START = date(2026, 1, 1)", "START = open('x')"),
            "rule modules call only the names they import",
        ),
        (
            ("START = date(2026, 1, 1)", "START = date.today()"),
            "rule modules call only the names they import",
        ),
        (('"""Rules."""', 'print("x")'), "rule modules hold data only, not Expr"),
        (('"""Rules."""', "import os"), "rule modules hold data only, not Import"),
        (
            ("from datetime import date", "from os import remove as date"),
            "rule modules import only from datetime, decimal, tystio",
        ),
        ((", effective=Effective()", ""), "a rule item needs effective"),
        (('id="first_rule"', 'id="First Rule"'), "id must be ASCII snake_case text"),
        (('term="용어"', 'term=""'), "term must be the source-language term as text"),
        (
            ('source="어느 법 제3조제1항"', 'source="어느 법"'),
            "source must cite an article (제N조)",
        ),
        (('source="어느 법 제3조제1항"', "source=SOURCE"), "source must cite an article (제N조)"),
    ],
)
def test_rule_data_that_is_not_plain_cited_data_fails(
    tmp_path: Path, change: tuple[str, str], problem: str
) -> None:
    fake_pack(tmp_path, GOOD.replace(*change))
    assert problem in found(tmp_path)


def test_duplicate_and_untested_ids_fail(tmp_path: Path) -> None:
    twice = GOOD.replace(
        "RULES = (",
        'RULES = (\n    Rule(id="first_rule", term="t", source="제1조", effective=Effective()),',
    )
    fake_pack(tmp_path, twice, tests="")
    assert found(tmp_path) == [
        "id 'first_rule' is also used in "
        "packs/governance/xx/src/tystio/packs/xx/_rules/y2026/topic.py",
        "rule 'first_rule' has no test naming it",
    ]


def test_the_rules_folder_holds_only_year_folders_with_bare_inits(tmp_path: Path) -> None:
    pack = fake_pack(tmp_path, GOOD)
    rules = pack / "src" / "tystio" / "packs" / "xx" / "_rules"
    (rules / "helpers.py").write_text("", "utf-8")
    (rules / "y2027").mkdir()
    (rules / "y2026" / "__init__.py").write_text("X = 1\n", "utf-8")
    (rules / "y2026" / "nested").mkdir()
    (rules / "__pycache__").mkdir()
    assert found(tmp_path) == [
        "_rules holds __init__.py and y<year> folders only",
        "a year folder holds modules only, not folders",
        "must exist and hold a docstring only",
        "must exist and hold a docstring only",
    ]


def test_main_reports_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_pack(tmp_path, GOOD, tests="")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    assert checker.main([]) == 1
