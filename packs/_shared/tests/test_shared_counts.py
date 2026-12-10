import importlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest

PACK = Path(__file__).parents[2].name
counts = importlib.import_module(f"motif.packs.{PACK}._shared.counts")


@dataclass(frozen=True)
class Reading:
    value: Decimal
    exact: bool


def read(text: str) -> Reading:
    if text == "?":
        raise ValueError("unreadable")
    return Reading(Decimal(text.removeprefix("~")), not text.startswith("~"))


def test_a_whole_exact_count_is_read() -> None:
    assert counts.whole_count("m", read, "3", "3 days") == 3
    assert counts.whole_count("m", read, "0", "0 days") == 0


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("?", r"has no count in '\?'"),
        ("~3", "needs an exact count, not '~3'"),
        ("1.5", r"needs whole counts, not '1\.5'"),
        ("-1", "needs whole counts, not '-1'"),
    ],
)
def test_a_count_that_is_not_whole_and_exact_is_refused(text: str, problem: str) -> None:
    with pytest.raises(ValueError, match=f"^m: text: 'all' {problem}$"):
        counts.whole_count("m", read, text, "all")
