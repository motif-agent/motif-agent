import importlib
from datetime import date
from pathlib import Path

import pytest

PACK = Path(__file__).parents[2].name
dates = importlib.import_module(f"motif.packs.{PACK}._shared.dates")


@pytest.mark.parametrize(
    ("months", "expected"), [(0, (2026, 1)), (11, (2026, 12)), (12, (2027, 1)), (-1, (2025, 12))]
)
def test_month_after_carries_into_the_year(months: int, expected: tuple[int, int]) -> None:
    assert dates.month_after(date(2026, 1, 31), months) == expected


def test_shifted_keeps_the_day_or_the_last_day_of_a_shorter_month() -> None:
    assert dates.shifted(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert dates.shifted(date(2026, 1, 15), -2) == date(2025, 11, 15)
    assert dates.last_day(2028, 2) == 29


def test_day_in_month_reads_none_as_the_last_day() -> None:
    assert dates.day_in_month(date(2026, 1, 10), 1, None) == date(2026, 2, 28)
    assert dates.day_in_month(date(2026, 1, 10), 1, 3) == date(2026, 2, 3)


def test_in_week_counts_from_the_monday_of_this_week() -> None:
    wednesday = date(2026, 12, 9)
    assert dates.in_week(wednesday, 0, 0) == date(2026, 12, 7)
    assert dates.in_week(wednesday, 1, 4) == date(2026, 12, 18)
