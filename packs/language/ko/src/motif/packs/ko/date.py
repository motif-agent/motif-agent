import re
from calendar import monthrange
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta
from types import MappingProxyType
from typing import Any

from motif.packs.ko import number, period

MODULE = "packs/ko/date.py"
MONTHS_PER_YEAR = 12
WEEKDAYS = "월화수목금토일"
DAY_OFFSETS = MappingProxyType(
    {
        "그저께": -2,
        "그제": -2,
        "어제": -1,
        "오늘": 0,
        "내일": 1,
        "모레": 2,
        "내일모레": 2,
        "글피": 3,
    }
)
PERIOD_OFFSETS = MappingProxyType(
    {"저번": -1, "지난": -1, "이번": 0, "다음": 1, "담": 1, "다다음": 2}
)
DIRECTIONS = MappingProxyType({"전": -1, "후": 1, "뒤": 1})
DAYS_PER_UNIT = MappingProxyType({"일": 1, "주": 7, "주일": 7})
MONTH_UNITS = ("개월", "달")
YEAR_UNITS = ("년",)


def _one_of(words: Iterable[str]) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


NOT_AFTER_HANGUL = "(?<![가-힣])"
UNITS = _one_of((*DAYS_PER_UNIT, *MONTH_UNITS, *YEAR_UNITS))
WORD_COUNTED = (
    rf"{NOT_AFTER_HANGUL}(?:[{number.SINO}]+(?:주일|주|일|\s?(?:개월|년))"
    rf"|(?:{number.NATIVE_WORD})\s?(?:달|해|주)"
    rf"|{_one_of(period.WORDS)})"
)
NOT_AFTER_DIGIT = r"(?<!\d)(?<!\d[.,])"
PARTICLES = "은는이가을를에의도"
WORD_END = f"(?=[{PARTICLES}]?(?![가-힣]))"
PERIOD = f"{NOT_AFTER_HANGUL}(?:{_one_of(PERIOD_OFFSETS)})"
UNMODELLED_QUALIFIER = re.compile(rf"\s*(?:부터|까지|[~∼〜]|(?:이후|이전|이내|후|뒤|전){WORD_END})")
DATE_EXPRESSION = re.compile(
    "|".join(
        (
            rf"{NOT_AFTER_DIGIT}(?P<iso_year>\d{{4}})(?P<separator>[-/]|\.\s?)"
            rf"(?P<iso_month>\d{{1,2}})(?P=separator)(?P<iso_day>\d{{1,2}})(?!\d)",
            rf"{NOT_AFTER_DIGIT}(?P<full_year>\d{{4}})년\s*"
            rf"(?P<full_month>\d{{1,2}})월\s*(?P<full_day>\d{{1,2}})일",
            r"(?<![\d년])(?<!년\s)(?P<named_month>\d{1,2})월\s*(?P<named_day>\d{1,2})일",
            r"^\s*(?P<slash_month>\d{1,2})/(?P<slash_day>\d{1,2})"
            rf"(?=\s*(?:\([{WEEKDAYS}]\))?[{PARTICLES}]?\s*$)",
            rf"{NOT_AFTER_DIGIT}(?P<count>\d+)\s*(?P<unit>{UNITS})"
            rf"\s*(?P<direction>{_one_of(DIRECTIONS)}){WORD_END}",
            rf"(?P<word_count>{WORD_COUNTED})\s*(?P<word_direction>{_one_of(DIRECTIONS)}){WORD_END}",
            rf"(?P<week>{PERIOD})\s*주\s*(?P<week_day>[{WEEKDAYS}])요일",
            rf"(?P<unanchored_weekday>[{WEEKDAYS}]요일)",
            rf"(?P<month>{PERIOD})\s*달\s*(?:(?P<month_day>\d{{1,2}})일|(?P<month_end>월?말일?))",
            r"(?P<this_month_end>(?<![가-힣\d])월말)",
            rf"{NOT_AFTER_HANGUL}(?P<day_word>{_one_of(DAY_OFFSETS)}){WORD_END}",
        )
    )
)


APPROXIMATE_BEFORE = re.compile(rf"{NOT_AFTER_HANGUL}(?:{_one_of(number.APPROXIMATE)})\s*$")
APPROXIMATE_AFTER = re.compile(rf"\s*(?:{_one_of(number.APPROXIMATE_AFTER)}){WORD_END}")
RELATIVE_MENTION = re.compile(
    rf"{NOT_AFTER_HANGUL}(?:{_one_of(DAY_OFFSETS)})"
    rf"|(?:{NOT_AFTER_DIGIT}\d+\s*(?:{UNITS})|{WORD_COUNTED})"
    rf"\s*(?:{_one_of(DIRECTIONS)})"
)


def _month_after(today: date, months: int) -> tuple[int, int]:
    year, month_index = divmod(
        today.year * MONTHS_PER_YEAR + today.month - 1 + months, MONTHS_PER_YEAR
    )
    return year, month_index + 1


def _last_day_of(year: int, month: int) -> int:
    return monthrange(year, month)[1]


def _shifted_by_months(today: date, months: int) -> date:
    year, month = _month_after(today, months)
    return date(year, month, min(today.day, _last_day_of(year, month)))


def _day_in_month(today: date, months: int, day: str | None) -> date:
    year, month = _month_after(today, months)
    return date(year, month, _last_day_of(year, month) if day is None else int(day))


def _weekday_in_week(today: date, weeks: int, weekday: int) -> date:
    monday = today - timedelta(days=today.weekday())
    return monday + timedelta(weeks=weeks, days=weekday)


type Reader = Callable[[Mapping[str, Any], date], date | None]


def _iso(part: Mapping[str, Any], today: date) -> date:
    return date(int(part["iso_year"]), int(part["iso_month"]), int(part["iso_day"]))


def _full(part: Mapping[str, Any], today: date) -> date:
    return date(int(part["full_year"]), int(part["full_month"]), int(part["full_day"]))


def _named(part: Mapping[str, Any], today: date) -> date:
    return date(today.year, int(part["named_month"]), int(part["named_day"]))


def _slashed(part: Mapping[str, Any], today: date) -> date:
    return date(today.year, int(part["slash_month"]), int(part["slash_day"]))


def _counted(part: Mapping[str, Any], today: date) -> date:
    amount = int(part["count"]) * DIRECTIONS[part["direction"]]
    if part["unit"] in YEAR_UNITS:
        return _shifted_by_months(today, amount * MONTHS_PER_YEAR)
    if part["unit"] in MONTH_UNITS:
        return _shifted_by_months(today, amount)
    return today + timedelta(days=amount * DAYS_PER_UNIT[part["unit"]])


def _worded(part: Mapping[str, Any], today: date) -> date:
    length = period.parse(part["word_count"])
    sign = DIRECTIONS[part["word_direction"]]
    months = length.years * MONTHS_PER_YEAR + length.months
    return _shifted_by_months(today, sign * months) + timedelta(days=sign * length.days)


def _unanchored(part: Mapping[str, Any], today: date) -> None:
    return None


def _in_week(part: Mapping[str, Any], today: date) -> date:
    weekday = WEEKDAYS.index(part["week_day"])
    return _weekday_in_week(today, PERIOD_OFFSETS[part["week"]], weekday)


def _in_month(part: Mapping[str, Any], today: date) -> date:
    return _day_in_month(today, PERIOD_OFFSETS[part["month"]], part["month_day"])


def _month_end(part: Mapping[str, Any], today: date) -> date:
    return _day_in_month(today, 0, None)


def _day_word(part: Mapping[str, Any], today: date) -> date:
    return today + timedelta(days=DAY_OFFSETS[part["day_word"]])


READERS: tuple[tuple[str, Reader], ...] = (
    ("iso_year", _iso),
    ("full_year", _full),
    ("named_month", _named),
    ("slash_month", _slashed),
    ("count", _counted),
    ("word_count", _worded),
    ("unanchored_weekday", _unanchored),
    ("week", _in_week),
    ("month", _in_month),
    ("this_month_end", _month_end),
)


def _date_of(part: Mapping[str, Any], today: date) -> date | None:
    for group, read in READERS:
        if part[group]:
            return read(part, today)
    return _day_word(part, today)


def resolve(expression: str, today: date) -> date | None:
    """The one date the expression names, or None to leave it to the model."""
    if not isinstance(expression, str):
        raise ValueError(f"{MODULE}: expression: must be a string")
    if not isinstance(today, date) or isinstance(today, datetime):
        raise ValueError(f"{MODULE}: today: must be a date")
    found = list(DATE_EXPRESSION.finditer(expression))
    if len(found) != 1 or UNMODELLED_QUALIFIER.match(expression, found[0].end()):
        return None
    if APPROXIMATE_BEFORE.search(expression, 0, found[0].start()):
        return None
    if APPROXIMATE_AFTER.match(expression, found[0].end()):
        return None
    if len(RELATIVE_MENTION.findall(expression)) > 1:
        return None
    try:
        return _date_of(found[0].groupdict(), today)
    except (ValueError, OverflowError):
        return None


__all__ = ["resolve"]
