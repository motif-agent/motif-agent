"""English date rules for ``date.resolve``; ranges, ``next Friday`` and ``3/5`` go to the model."""

import re
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from types import MappingProxyType

from motif.packs.en import number
from motif.packs.en._shared.dates import MONTHS_PER_YEAR, day_in_month, in_week, shifted
from motif.packs.en._shared.limits import MAX_VALUE_LENGTH

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
Reader = Callable[[Mapping[str, str], date], date | None]
MODULE = "packs/en/date.py"
MONTH_NUMBERS = MappingProxyType(
    {name: index for index, name in enumerate(MONTHS, start=1)}
    | {name[:3]: index for index, name in enumerate(MONTHS, start=1)}
    | {"sept": 9}
)
DAY_WORDS = MappingProxyType(
    {
        "the day before yesterday": -2,
        "yesterday": -1,
        "today": 0,
        "tomorrow": 1,
        "the day after tomorrow": 2,
    }
)
UNIT_DAYS = MappingProxyType({"day": 1, "week": 7, "fortnight": 14})
WEEK_OFFSETS = MappingProxyType({"last": -1, "this": 0, "next": 1})
MONTH_OFFSETS = MappingProxyType({"last": -1, "this": 0, "the": 0, "next": 1})

WEEKDAY = "|".join(WEEKDAYS)
MONTH = "|".join(map(re.escape, sorted(MONTH_NUMBERS, key=len, reverse=True)))
COUNT = r"(?P<count>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+|an?|[a-z]+(?:[\s-][a-z]+)*?)"
UNIT = r"(?P<unit>day|week|fortnight|month|year)s?"
PATTERNS = (
    re.compile(r"(?P<year>[0-9]{4})-(?P<month_number>[0-9]{2})-(?P<day>[0-9]{2})"),
    re.compile(rf"(?P<day_word>{'|'.join(DAY_WORDS)})"),
    re.compile(rf"in {COUNT} {UNIT}"),
    re.compile(rf"{COUNT} {UNIT} (?P<direction>ago|from now|from today)"),
    re.compile(rf"this (?P<this_weekday>{WEEKDAY})"),
    re.compile(rf"(?P<week_weekday>{WEEKDAY}),? (?P<week>last|this|next) week"),
    re.compile(rf"(?P<week_before>last|this|next) week,? (?P<weekday_after>{WEEKDAY})"),
    re.compile(
        rf"(?P<name_month>{MONTH})\.? (?P<name_day>[0-9]{{1,2}})(?:st|nd|rd|th)?"
        rf"(?:,? (?P<name_year>[0-9]{{4}}))?"
    ),
    re.compile(
        rf"(?:the )?(?P<day_month>[0-9]{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<month_name>{MONTH})"
        rf"\.?(?:,? (?P<month_year>[0-9]{{4}}))?"
    ),
    re.compile(r"(?:the )?end of (?:(?P<end>last|this|the|next) )?month"),
)
LEADING = re.compile(r"^on\s+")


def _count(text: str) -> int | None:
    if text in ("a", "an"):
        return 1
    try:
        reading = number.parse(text)
    except ValueError:
        return None
    value = reading.value
    if not reading.exact or value != value.to_integral_value() or value < 0:
        return None
    return int(value)


def _relative(found: Mapping[str, str], today: date, sign: int) -> date | None:
    count = _count(found["count"])
    if count is None:
        return None
    unit = found["unit"]
    if unit in UNIT_DAYS:
        return today + timedelta(days=sign * count * UNIT_DAYS[unit])
    return shifted(today, sign * count * (MONTHS_PER_YEAR if unit == "year" else 1))


def _named(month: str, day: str, year: str | None, today: date) -> date:
    return date(int(year) if year else today.year, MONTH_NUMBERS[month], int(day))


def _numeric(found: Mapping[str, str], today: date) -> date:
    return date(int(found["year"]), int(found["month_number"]), int(found["day"]))


def _day_word(found: Mapping[str, str], today: date) -> date:
    return today + timedelta(days=DAY_WORDS[found["day_word"]])


def _counted(found: Mapping[str, str], today: date) -> date | None:
    return _relative(found, today, -1 if found.get("direction") == "ago" else 1)


def _this_weekday(found: Mapping[str, str], today: date) -> date | None:
    coming = in_week(today, 0, WEEKDAYS.index(found["this_weekday"]))
    return coming if coming >= today else None


def _week_weekday(found: Mapping[str, str], today: date) -> date:
    return in_week(today, WEEK_OFFSETS[found["week"]], WEEKDAYS.index(found["week_weekday"]))


def _weekday_after(found: Mapping[str, str], today: date) -> date:
    return in_week(
        today, WEEK_OFFSETS[found["week_before"]], WEEKDAYS.index(found["weekday_after"])
    )


def _name_month(found: Mapping[str, str], today: date) -> date | None:
    return _named(found["name_month"], found["name_day"], found.get("name_year"), today)


def _month_name(found: Mapping[str, str], today: date) -> date | None:
    return _named(found["month_name"], found["day_month"], found.get("month_year"), today)


READERS: tuple[tuple[str, Reader], ...] = (
    ("year", _numeric),
    ("day_word", _day_word),
    ("count", _counted),
    ("this_weekday", _this_weekday),
    ("week_weekday", _week_weekday),
    ("weekday_after", _weekday_after),
    ("name_month", _name_month),
    ("month_name", _month_name),
)


def _read(found: Mapping[str, str], today: date) -> date | None:
    for group, read in READERS:
        if group in found:
            return read(found, today)
    return day_in_month(today, MONTH_OFFSETS[found.get("end", "this")], None)


def resolve(expression: str, today: date) -> date | None:
    """The one date the expression names, or None for the model; a past ``this Friday`` is None."""
    if not isinstance(expression, str):
        raise ValueError(f"{MODULE}: expression: must be a string")
    if not isinstance(today, date) or isinstance(today, datetime):
        raise ValueError(f"{MODULE}: today: must be a date")
    if len(expression) > MAX_VALUE_LENGTH:
        return None
    text = LEADING.sub("", " ".join(expression.lower().split()).rstrip(".!?"))
    for pattern in PATTERNS:
        found = pattern.fullmatch(text)
        if found is not None:
            try:
                return _read({k: v for k, v in found.groupdict().items() if v}, today)
            except (ValueError, OverflowError):
                return None
    return None


__all__ = ["resolve"]
