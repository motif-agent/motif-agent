"""Korean date rules for ``date.resolve``; a sentence naming one date, else the model."""

import re
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from types import MappingProxyType
from typing import Any

from motif.packs.ko import number, period
from motif.packs.ko._number_native import NATIVE_WORD
from motif.packs.ko._number_sino import SINO
from motif.packs.ko._shared.dates import MONTHS_PER_YEAR, day_in_month, in_week, shifted
from motif.packs.ko._shared.digits import ascii_digits
from motif.packs.ko._shared.limits import resolve_text
from motif.packs.ko._shared.text import one_of

MODULE = "packs/ko/date.py"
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
YEAR_OFFSETS = MappingProxyType(
    {
        "재작년": -2,
        "지지난해": -2,
        "작년": -1,
        "지난해": -1,
        "올해": 0,
        "금년": 0,
        "내년": 1,
        "명년": 1,
        "다음해": 1,
        "내후년": 2,
        "후년": 2,
        "다다음해": 2,
    }
)
DIRECTIONS = MappingProxyType({"전": -1, "후": 1, "뒤": 1})
DAYS_PER_UNIT = MappingProxyType({"일": 1, "주": 7, "주일": 7})
MONTH_UNITS = ("개월", "달")
YEAR_UNITS = ("년",)


NOT_AFTER_HANGUL = "(?<![가-힣])"
UNITS = one_of((*DAYS_PER_UNIT, *MONTH_UNITS, *YEAR_UNITS))
WORD_COUNTED = (
    rf"{NOT_AFTER_HANGUL}(?:[{SINO}]+(?:주일|주|일|\s?(?:개월|년))"
    rf"|(?:{NATIVE_WORD})\s?(?:달|해|주)"
    rf"|{one_of(period.WORDS)})"
)
NOT_AFTER_DIGIT = r"(?<![0-9])(?<![0-9][.,])"
PARTICLES = "은는이가을를에의도"
WORD_END = f"(?=[{PARTICLES}]?(?![가-힣]))"
PERIOD = f"{NOT_AFTER_HANGUL}(?:{one_of(PERIOD_OFFSETS)})"
SPACED_HAE = r"\s?해"
YEAR_WORD = f"{NOT_AFTER_HANGUL}(?:{one_of(YEAR_OFFSETS).replace('해', SPACED_HAE)})"
OTHER_YEAR = one_of(word for word, offset in YEAR_OFFSETS.items() if offset)
YEAR_PARTICLE = "(?:에는|에도|엔|[에의은는도])?"
UNMODELLED_QUALIFIER = re.compile(
    rf"\s*(?:부터|까지|[~∼〜]|(?:전후|이후|이전|이내|후|뒤|전){WORD_END})"
)
DATE_EXPRESSION = re.compile(
    "|".join(
        (
            rf"{NOT_AFTER_DIGIT}(?P<iso_year>[0-9]{{4}})(?P<separator>[-/]|\.\s?)"
            rf"(?P<iso_month>[0-9]{{1,2}})(?P=separator)(?P<iso_day>[0-9]{{1,2}})(?![0-9])",
            rf"{NOT_AFTER_DIGIT}(?P<full_year>[0-9]{{4}})년\s*"
            rf"(?P<full_month>[0-9]{{1,2}})월\s*(?P<full_day>[0-9]{{1,2}})일",
            rf"(?P<year_word>{YEAR_WORD}){YEAR_PARTICLE}\s*"
            r"(?P<year_month>[0-9]{1,2})월\s*(?P<year_day>[0-9]{1,2})일",
            r"(?<![0-9년])(?<!년\s)(?P<named_month>[0-9]{1,2})월\s*(?P<named_day>[0-9]{1,2})일",
            r"^\s*(?P<slash_month>[0-9]{1,2})/(?P<slash_day>[0-9]{1,2})"
            rf"(?=\s*(?:\([{WEEKDAYS}]\))?[{PARTICLES}]?\s*$)",
            rf"{NOT_AFTER_DIGIT}(?P<count>[0-9]+)\s*(?P<unit>{UNITS})"
            rf"\s*(?P<direction>{one_of(DIRECTIONS)}){WORD_END}",
            rf"(?P<word_count>{WORD_COUNTED})\s*(?P<word_direction>{one_of(DIRECTIONS)}){WORD_END}",
            rf"(?P<week>{PERIOD})\s*주\s*(?P<week_day>[{WEEKDAYS}])요일",
            rf"(?P<unanchored_weekday>[{WEEKDAYS}]요일)",
            rf"(?P<month>{PERIOD})\s*달\s*(?:(?P<month_day>[0-9]{{1,2}})일|(?P<month_end>월?말일?))",
            r"(?P<this_month_end>(?<![가-힣0-9])월말)",
            rf"{NOT_AFTER_HANGUL}(?P<day_word>{one_of(DAY_OFFSETS)}){WORD_END}",
        )
    )
)


APPROXIMATE_BEFORE = re.compile(rf"{NOT_AFTER_HANGUL}(?:{one_of(number.APPROXIMATE)})\s*$")
APPROXIMATE_AFTER = re.compile(rf"\s*(?:{one_of(number.APPROXIMATE_AFTER)}){WORD_END}")
RELATIVE_MENTION = re.compile(
    rf"{NOT_AFTER_HANGUL}(?:{one_of(DAY_OFFSETS)})"
    rf"|(?:{NOT_AFTER_DIGIT}[0-9]+\s*(?:{UNITS})|{WORD_COUNTED})"
    rf"\s*(?:{one_of(DIRECTIONS)})"
)


COUNTED_BEFORE = re.compile(rf"(?:[0-9]\s*(?:{UNITS})|{WORD_COUNTED})\s*$")
PERIOD_BEFORE = re.compile(rf"(?:{one_of(PERIOD_OFFSETS)})\s*$")
YEAR_BEFORE = re.compile(
    rf"{NOT_AFTER_HANGUL}(?:{OTHER_YEAR.replace('해', SPACED_HAE)})[가-힣]*\s*$"
)
PARTS_BEFORE = MappingProxyType(
    {
        "named_month": YEAR_BEFORE,
        "count": COUNTED_BEFORE,
        "word_count": COUNTED_BEFORE,
        "week": PERIOD_BEFORE,
        "month": PERIOD_BEFORE,
    }
)


type Reader = Callable[[Mapping[str, Any], date], date | None]


def _day_number(text: str | None) -> int | None:
    return None if text is None else int(text)


def _iso(part: Mapping[str, Any], today: date) -> date:
    return date(int(part["iso_year"]), int(part["iso_month"]), int(part["iso_day"]))


def _full(part: Mapping[str, Any], today: date) -> date:
    return date(int(part["full_year"]), int(part["full_month"]), int(part["full_day"]))


def _named(part: Mapping[str, Any], today: date) -> date:
    return date(today.year, int(part["named_month"]), int(part["named_day"]))


def _in_year(part: Mapping[str, Any], today: date) -> date:
    year = today.year + YEAR_OFFSETS[re.sub(r"\s", "", part["year_word"])]
    return date(year, int(part["year_month"]), int(part["year_day"]))


def _slashed(part: Mapping[str, Any], today: date) -> date:
    return date(today.year, int(part["slash_month"]), int(part["slash_day"]))


def _counted(part: Mapping[str, Any], today: date) -> date:
    amount = int(part["count"]) * DIRECTIONS[part["direction"]]
    if part["unit"] in YEAR_UNITS:
        return shifted(today, amount * MONTHS_PER_YEAR)
    if part["unit"] in MONTH_UNITS:
        return shifted(today, amount)
    return today + timedelta(days=amount * DAYS_PER_UNIT[part["unit"]])


def _worded(part: Mapping[str, Any], today: date) -> date:
    length = period.parse(part["word_count"])
    sign = DIRECTIONS[part["word_direction"]]
    months = length.years * MONTHS_PER_YEAR + length.months
    return shifted(today, sign * months) + timedelta(days=sign * length.days)


def _unanchored(part: Mapping[str, Any], today: date) -> None:
    return None


def _in_week(part: Mapping[str, Any], today: date) -> date:
    weekday = WEEKDAYS.index(part["week_day"])
    return in_week(today, PERIOD_OFFSETS[part["week"]], weekday)


def _in_month(part: Mapping[str, Any], today: date) -> date:
    return day_in_month(today, PERIOD_OFFSETS[part["month"]], _day_number(part["month_day"]))


def _month_end(part: Mapping[str, Any], today: date) -> date:
    return day_in_month(today, 0, None)


def _day_word(part: Mapping[str, Any], today: date) -> date:
    return today + timedelta(days=DAY_OFFSETS[part["day_word"]])


READERS: tuple[tuple[str, Reader], ...] = (
    ("iso_year", _iso),
    ("full_year", _full),
    ("year_word", _in_year),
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


def _continued(expression: str, found: re.Match[str]) -> bool:
    """Whether a count, 다음 or year word before the match makes it part of a longer one."""
    return any(
        found[group] and pattern.search(expression, 0, found.start())
        for group, pattern in PARTS_BEFORE.items()
    )


def resolve(expression: str, today: date) -> date | None:
    """The one date the expression names, or None to leave it to the model."""
    text = resolve_text(MODULE, expression, today)
    if text is None:
        return None
    expression = ascii_digits(text)
    found = list(DATE_EXPRESSION.finditer(expression))
    if len(found) != 1 or UNMODELLED_QUALIFIER.match(expression, found[0].end()):
        return None
    if APPROXIMATE_BEFORE.search(expression, 0, found[0].start()):
        return None
    if _continued(expression, found[0]):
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
