from datetime import date, datetime
from decimal import Decimal

import pytest

from motif.agent.core.values import json_value
from motif.packs.finance.loan import interest


def test_actual_365_interest_on_ten_million_for_half_a_year() -> None:
    earned = interest.calculate(10_000_000, Decimal("0.05"), date(2026, 1, 1), date(2026, 7, 1))
    assert (earned.days, earned.basis, earned.amount) == (181, 365, Decimal("247945.21"))
    whole = interest.calculate("10000000", "0.05", "2026-01-01", "2026-07-01", places=0)
    assert whole.amount == Decimal("247945")
    assert json_value(whole) == {
        "principal": "10000000",
        "rate": "0.05",
        "start": "2026-01-01",
        "end": "2026-07-01",
        "convention": "act365",
        "days": 181,
        "basis": 365,
        "amount": "247945",
        "places": 0,
    }


def test_actual_360_divides_the_same_days_by_360() -> None:
    earned = interest.calculate(
        10_000_000, "0.05", date(2026, 1, 1), date(2026, 7, 1), convention="act360"
    )
    assert (earned.days, earned.basis, earned.amount) == (181, 360, Decimal("251388.89"))


@pytest.mark.parametrize(
    ("start", "end", "days"),
    [
        ("2026-01-31", "2026-03-31", 60),
        ("2026-01-30", "2026-03-31", 60),
        ("2026-01-15", "2026-03-31", 76),
        ("2026-01-31", "2026-02-28", 28),
        ("2025-12-15", "2026-06-15", 180),
    ],
)
def test_thirty_360_counts_months_of_thirty_days(start: str, end: str, days: int) -> None:
    earned = interest.calculate(36_000, "0.1", start, end, convention="thirty360")
    assert earned.days == days
    assert earned.amount == Decimal(days * 10).quantize(Decimal("0.01"))


def test_no_time_earns_no_interest() -> None:
    assert interest.calculate(1000, "0.05", "2026-01-01", "2026-01-01").amount == Decimal("0.00")


def test_halves_round_up() -> None:
    assert interest.calculate(365, "0.1", "2026-01-01", "2026-01-02", places=3).amount == (
        Decimal("0.100")
    )
    assert interest.calculate(73, "0.025", "2026-01-01", "2026-01-02", places=3).amount == (
        Decimal("0.005")
    )
    assert interest.calculate(73, "0.025", "2026-01-01", "2026-01-02", places=2).amount == (
        Decimal("0.01")
    )


@pytest.mark.parametrize(
    ("arguments", "options", "message"),
    [
        ((1.5, "0.05", "2026-01-01", "2026-02-01"), {}, "principal: must be a Decimal"),
        ((True, "0.05", "2026-01-01", "2026-02-01"), {}, "principal: must be a Decimal"),
        (("abc", "0.05", "2026-01-01", "2026-02-01"), {}, "principal: 'abc' is not a decimal"),
        (("NaN", "0.05", "2026-01-01", "2026-02-01"), {}, "principal: must be finite"),
        (
            (Decimal("Infinity"), "0.05", "2026-01-01", "2026-02-01"),
            {},
            "principal: must be finite",
        ),
        ((-1, "0.05", "2026-01-01", "2026-02-01"), {}, "principal: must not be negative"),
        ((1, "1.01", "2026-01-01", "2026-02-01"), {}, "rate: must be a fraction from 0 to 1"),
        ((1, "-0.01", "2026-01-01", "2026-02-01"), {}, "rate: must be a fraction from 0 to 1"),
        ((1, "0.05", 20260101, "2026-02-01"), {}, "start: must be a date or ISO 8601 text"),
        ((1, "0.05", "2026-01-01", "2026-02-30"), {}, "end: '2026-02-30' is not an ISO 8601"),
        ((1, "0.05", "2026-02-01", "2026-01-01"), {}, "end: 2026-01-01 is before start"),
        ((1, "0.05", "2026-01-01", "2026-02-01"), {"convention": "act366"}, "convention:"),
        ((1, "0.05", "2026-01-01", "2026-02-01"), {"places": True}, "places: must be an int"),
        ((1, "0.05", "2026-01-01", "2026-02-01"), {"places": -1}, "places: must be an int"),
        ((1, "0.05", "2026-01-01", "2026-02-01"), {"places": 13}, "places: must be an int"),
    ],
)
def test_bad_arguments_are_refused(
    arguments: tuple[object, ...], options: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=f"^packs/finance/loan/interest.py: {message}"):
        interest.calculate(*arguments, **options)  # type: ignore[arg-type]


def test_a_datetime_is_taken_as_its_date() -> None:
    read = interest.calculate("1000000", "0.05", datetime(2026, 1, 1, 9), date(2026, 7, 1))
    assert (read.start, read.days) == (date(2026, 1, 1), 181)
