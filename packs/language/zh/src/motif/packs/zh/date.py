"""Chinese date rules for ``date.resolve``; ranges and deadlines go to the model."""

import re
from calendar import monthrange
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from types import MappingProxyType

from motif.packs.zh import number

MODULE = "packs/zh/date.py"
MONTHS_PER_YEAR = 12
MAX_LENGTH = 64
DAY_WORDS = MappingProxyType(
    {
        "大前天": -3,
        "前天": -2,
        "昨天": -1,
        "昨日": -1,
        "今天": 0,
        "今日": 0,
        "明天": 1,
        "明日": 1,
        "后天": 2,
        "後天": 2,
        "大后天": 3,
        "大後天": 3,
    }
)
WEEKDAYS = MappingProxyType(
    {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
)
WEEK_OFFSETS = MappingProxyType(
    {
        "上": -1,
        "上个": -1,
        "上個": -1,
        "本": 0,
        "这": 0,
        "這": 0,
        "这个": 0,
        "這個": 0,
        "下": 1,
        "下个": 1,
        "下個": 1,
    }
)
MONTH_OFFSETS = MappingProxyType(
    {
        "上个": -1,
        "上個": -1,
        "上": -1,
        "本": 0,
        "这个": 0,
        "這個": 0,
        "下个": 1,
        "下個": 1,
        "下": 1,
    }
)
UNIT_DAYS = MappingProxyType(
    {
        "天": 1,
        "日": 1,
        "周": 7,
        "週": 7,
        "星期": 7,
        "个星期": 7,
        "個星期": 7,
        "礼拜": 7,
        "禮拜": 7,
        "个礼拜": 7,
        "個禮拜": 7,
    }
)
UNIT_MONTHS = MappingProxyType({"个月": 1, "個月": 1, "年": 12})
DIRECTIONS = MappingProxyType(
    {
        "后": 1,
        "後": 1,
        "以后": 1,
        "以後": 1,
        "之后": 1,
        "之後": 1,
        "前": -1,
        "以前": -1,
        "之前": -1,
    }
)


def _one_of(words: Iterable[str]) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


WEEK = r"(?:周|週|星期|礼拜|禮拜)"
DAY_SUFFIX = r"(?:日|号|號)"
SMALL = r"(?:[0-9]{1,2}|[一二三四五六七八九十]{1,3})"
YEAR = rf"(?:[0-9]{{4}}|[{''.join(number.POSITIONAL)}]{{4}})"
PATTERNS = (
    re.compile(
        r"(?P<year>[0-9]{4})(?P<separator>[-/.])(?P<month_number>[0-9]{1,2})"
        r"(?P=separator)(?P<day>[0-9]{1,2})"
    ),
    re.compile(
        rf"(?:(?P<full_year>{YEAR})年)?(?P<month>{SMALL})月(?P<month_day>{SMALL}){DAY_SUFFIX}"
    ),
    re.compile(rf"(?P<day_word>{_one_of(DAY_WORDS)})"),
    re.compile(
        rf"(?P<count>[0-9]+|[零〇一二两兩三四五六七八九十百]+)"
        rf"(?P<unit>{_one_of((*UNIT_DAYS, *UNIT_MONTHS))})(?P<direction>{_one_of(DIRECTIONS)})"
    ),
    re.compile(rf"(?P<week>{_one_of(WEEK_OFFSETS)}){WEEK}(?P<weekday>[{''.join(WEEKDAYS)}])"),
    re.compile(
        rf"(?P<month_offset>{_one_of(MONTH_OFFSETS)})月"
        rf"(?:(?P<offset_day>[0-9]{{1,2}}){DAY_SUFFIX}|(?P<month_end>底|末))"
    ),
    re.compile(r"(?P<this_month_end>月底|月末)"),
)


def _month_after(today: date, months: int) -> tuple[int, int]:
    year, index = divmod(today.year * MONTHS_PER_YEAR + today.month - 1 + months, MONTHS_PER_YEAR)
    return year, index + 1


def _year(text: str) -> int:
    return int("".join(number.POSITIONAL.get(character, character) for character in text))


def _small(text: str) -> int:
    return int(number.parse(text).value)


def _count(text: str) -> int | None:
    try:
        value = number.parse(text).value
    except ValueError:
        return None
    return int(value) if value == value.to_integral_value() else None


def _relative(found: dict[str, str], today: date) -> date | None:
    count = _count(found["count"])
    if count is None:
        return None
    amount = count * DIRECTIONS[found["direction"]]
    unit = found["unit"]
    if unit in UNIT_DAYS:
        return today + timedelta(days=amount * UNIT_DAYS[unit])
    year, month = _month_after(today, amount * UNIT_MONTHS[unit])
    return date(year, month, min(today.day, monthrange(year, month)[1]))


def _in_month(today: date, months: int, day: str | None) -> date:
    year, month = _month_after(today, months)
    return date(year, month, monthrange(year, month)[1] if day is None else int(day))


def _read(found: dict[str, str], today: date) -> date | None:
    if "year" in found:
        return date(int(found["year"]), int(found["month_number"]), int(found["day"]))
    if "month" in found:
        year = _year(found["full_year"]) if "full_year" in found else today.year
        return date(year, _small(found["month"]), _small(found["month_day"]))
    if "day_word" in found:
        return today + timedelta(days=DAY_WORDS[found["day_word"]])
    if "count" in found:
        return _relative(found, today)
    if "week" in found:
        monday = today - timedelta(days=today.weekday())
        return monday + timedelta(
            weeks=WEEK_OFFSETS[found["week"]], days=WEEKDAYS[found["weekday"]]
        )
    if "month_offset" in found:
        return _in_month(today, MONTH_OFFSETS[found["month_offset"]], found.get("offset_day"))
    return _in_month(today, 0, None)


def resolve(expression: str, today: date) -> date | None:
    """The one date the whole expression names, or None to leave it to the model."""
    if not isinstance(expression, str):
        raise ValueError(f"{MODULE}: expression: must be a string")
    if not isinstance(today, date) or isinstance(today, datetime):
        raise ValueError(f"{MODULE}: today: must be a date")
    if len(expression) > MAX_LENGTH:
        return None
    text = "".join(expression.translate(number.HALF_WIDTH).split()).rstrip("。！？!?")
    for pattern in PATTERNS:
        found = pattern.fullmatch(text)
        if found is not None:
            try:
                return _read({k: v for k, v in found.groupdict().items() if v}, today)
            except (ValueError, OverflowError):
                return None
    return None


__all__ = ["resolve"]
