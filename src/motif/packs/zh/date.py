"""Chinese date rules for the standard ``date.resolve`` block: 明天, 三天后, 下周五, 3月5日.

``date.resolve(ctx, "下周五", today=today, rules=zh.date.resolve)``, or a runtime made with
``zh.profile``. The whole expression must be one date; a range (到, 至, 起), a deadline
(之前, 以前) or two dates is left to the model. Weeks start on Monday, as 本周 does in China.
"""

import re
from calendar import monthrange
from collections.abc import Iterable
from datetime import date, timedelta

from motif.packs.zh import number

DAY_WORDS = {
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
WEEKDAYS = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
WEEK_OFFSETS = {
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
MONTH_OFFSETS = {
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
UNIT_DAYS = {
    "天": 1,
    "日": 1,
    "周": 7,
    "週": 7,
    "星期": 7,
    "个星期": 7,
    "個星期": 7,
    "礼拜": 7,
    "禮拜": 7,
}
UNIT_MONTHS = {"个月": 1, "個月": 1, "年": 12}
DIRECTIONS = {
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


def _one_of(words: Iterable[str]) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


WEEK = r"(?:周|週|星期|礼拜|禮拜)"
DAY_SUFFIX = r"(?:日|号|號)"
PATTERNS = (
    re.compile(r"(?P<year>[0-9]{4})-(?P<month_number>[0-9]{2})-(?P<day>[0-9]{2})"),
    re.compile(
        rf"(?:(?P<full_year>[0-9]{{4}})年)?(?P<month>[0-9]{{1,2}})月(?P<month_day>[0-9]{{1,2}}){DAY_SUFFIX}"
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
    year, index = divmod(today.year * 12 + today.month - 1 + months, 12)
    return year, index + 1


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
        year = int(found.get("full_year", today.year))
        return date(year, int(found["month"]), int(found["month_day"]))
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
    """The one date a Chinese expression names, counted from ``today``, or None."""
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
