import importlib
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

PACK = Path(__file__).parents[2].name
limits = importlib.import_module(f"motif.packs.{PACK}._shared.limits")


def test_a_value_is_read_up_to_its_limit() -> None:
    assert limits.value_text("m", "text", "x" * limits.MAX_VALUE_LENGTH) == "x" * 256
    with pytest.raises(ValueError, match=r"^m: text: longer than 256 characters$"):
        limits.value_text("m", "text", "x" * 257)


def test_running_text_is_scanned_up_to_its_limit() -> None:
    assert limits.running_text("m", "text", "x" * limits.MAX_TEXT_LENGTH)
    with pytest.raises(ValueError, match=r"^m: text: longer than 1000000 characters$"):
        limits.running_text("m", "text", "x" * (limits.MAX_TEXT_LENGTH + 1))


@pytest.mark.parametrize("check", ["value_text", "running_text"])
def test_a_value_must_be_a_string(check: str) -> None:
    with pytest.raises(ValueError, match=r"^m: text: must be a string$"):
        getattr(limits, check)("m", "text", 5)


def test_a_date_expression_over_its_limit_is_left_to_the_model() -> None:
    today = date(2026, 12, 6)
    assert limits.resolve_text("m", "x" * limits.MAX_VALUE_LENGTH, today) == "x" * 256
    assert limits.resolve_text("m", "x" * 257, today) is None


@pytest.mark.parametrize(
    ("expression", "today", "message"),
    [
        (None, date(2026, 12, 6), "expression: must be a string"),
        ("x" * 257, None, "today: must be a date"),
        ("x", datetime(2026, 12, 6, tzinfo=UTC), "today: must be a date"),
    ],
)
def test_a_date_expression_and_its_day_are_checked(
    expression: object, today: object, message: str
) -> None:
    with pytest.raises(ValueError, match=f"^m: {message}$"):
        limits.resolve_text("m", expression, today)
