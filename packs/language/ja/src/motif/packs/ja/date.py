"""Japanese date rules for ``date.resolve``; ranges, deadlines and week Sundays go to the model."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from types import MappingProxyType

from motif.packs.ja import number
from motif.packs.ja._shared.counts import whole_count
from motif.packs.ja._shared.dates import day_in_month, in_week, shifted
from motif.packs.ja._shared.digits import ascii_digits
from motif.packs.ja._shared.limits import resolve_text
from motif.packs.ja._shared.text import one_of

MODULE = "packs/ja/date.py"


@dataclass(frozen=True)
class Era:
    first_year: int
    start: date
    end: date | None


ERAS = MappingProxyType(
    {
        "明治": Era(1868, date(1873, 1, 1), date(1912, 7, 29)),
        "大正": Era(1912, date(1912, 7, 30), date(1926, 12, 24)),
        "昭和": Era(1926, date(1926, 12, 25), date(1989, 1, 7)),
        "平成": Era(1989, date(1989, 1, 8), date(2019, 4, 30)),
        "令和": Era(2019, date(2019, 5, 1), None),
    }
)
ERA_LETTERS = MappingProxyType({"M": "明治", "T": "大正", "S": "昭和", "H": "平成", "R": "令和"})
ERA_SIGNS = MappingProxyType(
    str.maketrans({"㍾": "明治", "㍽": "大正", "㍼": "昭和", "㍻": "平成", "㋿": "令和"})
)
FIRST_YEAR = "元"
DAY_WORDS = MappingProxyType(
    {
        **dict.fromkeys(("一昨々日", "一昨昨日", "さきおととい"), -3),
        **dict.fromkeys(("一昨日", "おととい", "おとつい"), -2),
        **dict.fromkeys(("昨日", "きのう"), -1),
        **dict.fromkeys(("今日", "本日", "きょう"), 0),
        **dict.fromkeys(("明日", "あした", "あす"), 1),
        **dict.fromkeys(("明後日", "あさって"), 2),
        **dict.fromkeys(("明々後日", "明明後日", "しあさって"), 3),
    }
)
WEEKDAYS = MappingProxyType({"月": 0, "火": 1, "水": 2, "木": 3, "金": 4, "土": 5, "日": 6})
SUNDAY = 6
WEEK_OFFSETS = MappingProxyType({"先々週": -2, "先週": -1, "今週": 0, "来週": 1, "再来週": 2})
MONTH_OFFSETS = MappingProxyType({"先々月": -2, "先月": -1, "今月": 0, "来月": 1, "再来月": 2})
YEAR_OFFSETS = MappingProxyType(
    {"一昨年": -2, "去年": -1, "昨年": -1, "今年": 0, "本年": 0, "来年": 1, "再来年": 2}
)
UNIT_DAYS = MappingProxyType({"日": 1, "週間": 7, "週": 7})
UNIT_MONTHS = MappingProxyType(
    {**dict.fromkeys(("か月", "ヶ月", "カ月", "ケ月", "ヵ月", "箇月"), 1), "年": 12}
)
DIRECTIONS = MappingProxyType({"後": 1, "前": -1})
PUNCTUATION = MappingProxyType(str.maketrans("．／－", "./-"))

SMALL = r"(?:[0-9]{1,2}|[〇一二三四五六七八九十]{1,3})"
YEAR = rf"(?:[0-9]{{4}}|[{''.join(number.POSITIONAL)}]{{4}})"
PATTERNS = (
    re.compile(
        r"(?P<year>[0-9]{4})(?P<separator>[-/.])(?P<month_number>[0-9]{1,2})"
        r"(?P=separator)(?P<day>[0-9]{1,2})"
    ),
    re.compile(
        rf"(?P<era_letter>[{''.join(ERA_LETTERS)}])(?P<letter_year>[0-9]{{1,2}})"
        r"(?P<letter_separator>[-/.])(?P<letter_month>[0-9]{1,2})"
        r"(?P=letter_separator)(?P<letter_day>[0-9]{1,2})"
    ),
    re.compile(
        rf"(?P<era>{one_of(ERAS)})(?P<era_year>{FIRST_YEAR}|{SMALL})年"
        rf"(?P<era_month>{SMALL})月(?P<era_day>{SMALL})日"
    ),
    re.compile(
        rf"(?:(?P<full_year>{YEAR})年|(?P<year_word>{one_of(YEAR_OFFSETS)}))?"
        rf"(?P<month>{SMALL})月(?P<month_day>{SMALL})日"
    ),
    re.compile(rf"(?P<day_word>{one_of(DAY_WORDS)})"),
    re.compile(
        rf"(?P<count>[0-9]+|[〇一二三四五六七八九十百千]+)"
        rf"(?P<unit>{one_of((*UNIT_DAYS, *UNIT_MONTHS))})(?P<direction>{one_of(DIRECTIONS)})"
    ),
    re.compile(rf"(?P<week>{one_of(WEEK_OFFSETS)})の?(?P<weekday>[{''.join(WEEKDAYS)}])曜日?"),
    re.compile(
        rf"(?P<month_offset>{one_of(MONTH_OFFSETS)})の?"
        rf"(?:(?P<offset_day>{SMALL})日|(?P<month_end>末))"
    ),
    re.compile(r"(?P<this_month_end>月末)"),
)

type Reader = Callable[[Mapping[str, str], date], date | None]


def _small(text: str) -> int:
    return int(number.parse(text).value)


def _in_era(name: str, year: int, month: int, day: int) -> date | None:
    era = ERAS[name]
    found = date(era.first_year + year - 1, month, day)
    if found < era.start or (era.end is not None and found > era.end):
        return None
    return found


def _era_year(text: str) -> int:
    return 1 if text == FIRST_YEAR else _small(text)


def _numeric(found: Mapping[str, str], today: date) -> date:
    return date(int(found["year"]), int(found["month_number"]), int(found["day"]))


def _lettered(found: Mapping[str, str], today: date) -> date | None:
    era = ERA_LETTERS[found["era_letter"]]
    year, month, day = (int(found[part]) for part in ("letter_year", "letter_month", "letter_day"))
    return _in_era(era, year, month, day)


def _named_era(found: Mapping[str, str], today: date) -> date | None:
    year = _era_year(found["era_year"])
    return _in_era(found["era"], year, _small(found["era_month"]), _small(found["era_day"]))


def _month_day(found: Mapping[str, str], today: date) -> date:
    year = today.year + YEAR_OFFSETS.get(found.get("year_word", ""), 0)
    if "full_year" in found:
        year = _small(found["full_year"])
    return date(year, _small(found["month"]), _small(found["month_day"]))


def _day_word(found: Mapping[str, str], today: date) -> date:
    return today + timedelta(days=DAY_WORDS[found["day_word"]])


def _relative(found: Mapping[str, str], today: date) -> date:
    count = whole_count(MODULE, number.parse, found["count"], found["count"])
    amount = count * DIRECTIONS[found["direction"]]
    unit = found["unit"]
    if unit in UNIT_DAYS:
        return today + timedelta(days=amount * UNIT_DAYS[unit])
    return shifted(today, amount * UNIT_MONTHS[unit])


def _in_week(found: Mapping[str, str], today: date) -> date | None:
    weekday = WEEKDAYS[found["weekday"]]
    if SUNDAY in (weekday, today.weekday()):
        return None
    return in_week(today, WEEK_OFFSETS[found["week"]], weekday)


def _in_month(found: Mapping[str, str], today: date) -> date:
    day = found.get("offset_day")
    return day_in_month(
        today, MONTH_OFFSETS[found["month_offset"]], None if day is None else _small(day)
    )


READERS: tuple[tuple[str, Reader], ...] = (
    ("year", _numeric),
    ("era_letter", _lettered),
    ("era", _named_era),
    ("month", _month_day),
    ("day_word", _day_word),
    ("count", _relative),
    ("week", _in_week),
    ("month_offset", _in_month),
)


def _read(found: Mapping[str, str], today: date) -> date | None:
    for group, read in READERS:
        if group in found:
            return read(found, today)
    return day_in_month(today, 0, None)


def resolve(expression: str, today: date) -> date | None:
    """The one date the whole expression names, or None; 明治 dates before 1873 were lunisolar."""
    checked = resolve_text(MODULE, expression, today)
    if checked is None:
        return None
    plain = ascii_digits(checked).translate(PUNCTUATION).translate(ERA_SIGNS)
    text = "".join(plain.split()).rstrip("。！？!?")
    for pattern in PATTERNS:
        found = pattern.fullmatch(text)
        if found is not None:
            try:
                return _read({k: v for k, v in found.groupdict().items() if v}, today)
            except (ValueError, OverflowError):
                return None
    return None


__all__ = ["resolve"]
