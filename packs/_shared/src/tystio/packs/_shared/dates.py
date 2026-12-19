"""Month and week arithmetic shared by the language packs' date rules."""

from calendar import monthrange
from datetime import date, timedelta

MONTHS_PER_YEAR = 12


def month_after(today: date, months: int) -> tuple[int, int]:
    """The (year, month) that is ``months`` after the month of ``today``."""
    year, index = divmod(today.year * MONTHS_PER_YEAR + today.month - 1 + months, MONTHS_PER_YEAR)
    return year, index + 1


def last_day(year: int, month: int) -> int:
    return monthrange(year, month)[1]


def shifted(today: date, months: int) -> date:
    """``today`` moved by whole months, keeping its day or the shorter month's last day."""
    year, month = month_after(today, months)
    return date(year, month, min(today.day, last_day(year, month)))


def day_in_month(today: date, months: int, day: int | None) -> date:
    """A day of the month ``months`` away; ``None`` means that month's last day."""
    year, month = month_after(today, months)
    return date(year, month, last_day(year, month) if day is None else day)


def in_week(today: date, weeks: int, weekday: int) -> date:
    """The ``weekday`` (Monday is 0) of the week ``weeks`` after the week of ``today``."""
    monday = today - timedelta(days=today.weekday())
    return monday + timedelta(weeks=weeks, days=weekday)
