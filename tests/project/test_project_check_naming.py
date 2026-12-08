import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_naming", ROOT / "scripts" / "check_naming.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main([]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("part", "problem"),
    [
        ("parse_number", "without underscores"),
        ("doc", "write 'document'"),
        ("calc", "write 'calculate'"),
        ("pro", "names a tier"),
        ("finance2", "not a standard name"),
        ("v2", "not a standard name"),
    ],
)
def test_a_part_outside_the_rules_is_reported(part: str, problem: str) -> None:
    [reported] = checker.part_problems(part)
    assert problem in reported


@pytest.mark.parametrize("part", ["iso20022", "iso8583", "sha256", "utf8", "hwpx", "ko"])
def test_standard_names_with_digits_pass(part: str) -> None:
    assert list(checker.part_problems(part)) == []


def test_a_name_must_end_in_an_approved_verb() -> None:
    assert checker.name_problems("ko.number.parse") == []
    assert checker.name_problems("guardrail", nouns=frozenset({"guardrail"})) == []
    assert checker.name_problems("finance.repayment") == [
        "finance.repayment: 'repayment' is not an approved verb"
    ]
    [refused] = checker.name_problems("ko.parse_number")
    assert refused.startswith("ko.parse_number: sdk/naming.py: name: 'parse_number'")


def test_public_paths_are_checked_and_private_ones_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = tmp_path / "packs" / "fin"
    pack.mkdir(parents=True)
    for name in ("__init__.py", "number.py", "parse_amount.py", "_day_count.py"):
        (pack / name).write_text("", "utf-8")
    monkeypatch.setattr(checker, "SOURCE", tmp_path)
    assert checker.path_problems(["packs"]) == [
        "motif.packs.fin.parse_amount: 'parse_amount' is not lowercase letters and digits "
        "without underscores",
        "motif.packs.fin: 'fin' is an abbreviation; write 'finance'",
    ]
