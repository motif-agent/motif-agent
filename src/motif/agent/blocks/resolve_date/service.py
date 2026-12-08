import re
from calendar import monthrange
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from motif.agent.blocks.common import BlockInvalid
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from motif.agent.sdk import Context

DecidedBy = Literal["rules", "model"]
# Rules read an expression on their own, without a model: a date, or None to pass it on.
type DateRules = Callable[[str, date], date | None]
DATE_FIELD = "date"
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
RESOLVE_PROMPT = (
    "Resolve the date expression in the input to one calendar date, counting from 'today' "
    "in the settings (weekday 0 is Monday). Answer null when it does not name a single date."
)
DATE_SCHEMA = object_schema(
    {DATE_FIELD: {"type": ["string", "null"], "format": "date"}}, [DATE_FIELD]
)

# Korean rules, the default of date.resolve since before packs. Their public home is
# motif.packs.ko.date; they stay here, listed in scripts/check_boundary.py, until 1.0.
WEEKDAYS = "월화수목금토일"
DAY_OFFSETS = {
    "그저께": -2,
    "그제": -2,
    "어제": -1,
    "오늘": 0,
    "내일": 1,
    "모레": 2,
    "내일모레": 2,
    "글피": 3,
}
PERIOD_OFFSETS = {"지난": -1, "이번": 0, "다음": 1}
DIRECTIONS = {"전": -1, "후": 1, "뒤": 1}
DAYS_PER_UNIT = {"일": 1, "주": 7}
MONTH_UNITS = ("개월", "달")


def one_of(words: Iterable[str]) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


NOT_AFTER_HANGUL = "(?<![가-힣])"
NOT_AFTER_DIGIT = r"(?<!\d)(?<!\d[.,])"
PARTICLES = "은는이가을를에의도"
WORD_END = f"(?=[{PARTICLES}]?(?![가-힣]))"
PERIOD = f"{NOT_AFTER_HANGUL}(?:{one_of(PERIOD_OFFSETS)})"
UNMODELLED_QUALIFIER = re.compile(rf"\s*(?:부터|까지|[~∼〜]|(?:이후|이전|이내|후|뒤|전){WORD_END})")
DATE_EXPRESSION = re.compile(
    "|".join(
        (
            rf"{NOT_AFTER_DIGIT}(?P<iso_year>\d{{4}})(?P<separator>[-./])"
            rf"(?P<iso_month>\d{{1,2}})(?P=separator)(?P<iso_day>\d{{1,2}})(?!\d)",
            rf"{NOT_AFTER_DIGIT}(?P<full_year>\d{{4}})년\s*"
            rf"(?P<full_month>\d{{1,2}})월\s*(?P<full_day>\d{{1,2}})일",
            r"(?<![\d년])(?<!년\s)(?P<named_month>\d{1,2})월\s*(?P<named_day>\d{1,2})일",
            r"^\s*(?P<slash_month>\d{1,2})/(?P<slash_day>\d{1,2})"
            rf"(?=\s*(?:\([{WEEKDAYS}]\))?[{PARTICLES}]?\s*$)",
            rf"{NOT_AFTER_DIGIT}(?P<count>\d+)\s*(?P<unit>{one_of((*DAYS_PER_UNIT, *MONTH_UNITS))})"
            rf"\s*(?P<direction>{one_of(DIRECTIONS)}){WORD_END}",
            rf"(?P<week>{PERIOD})\s*주\s*(?P<week_day>[{WEEKDAYS}])요일",
            rf"(?P<unanchored_weekday>[{WEEKDAYS}]요일)",
            rf"(?P<month>{PERIOD})\s*달\s*(?:(?P<month_day>\d{{1,2}})일|(?P<month_end>월?말일?))",
            r"(?P<this_month_end>(?<![가-힣\d])월말)",
            rf"{NOT_AFTER_HANGUL}(?P<day_word>{one_of(DAY_OFFSETS)}){WORD_END}",
        )
    )
)


RELATIVE_MENTION = re.compile(
    rf"{NOT_AFTER_HANGUL}(?:{one_of(DAY_OFFSETS)})"
    rf"|{NOT_AFTER_DIGIT}\d+\s*(?:{one_of((*DAYS_PER_UNIT, *MONTH_UNITS))})"
    rf"\s*(?:{one_of(DIRECTIONS)})"
)


class DateInvalid(BlockInvalid): ...


@dataclass(frozen=True)
class ResolvedDate:
    value: date | None
    decided_by: DecidedBy

    def to_dict(self) -> dict[str, Any]:
        return {
            DATE_FIELD: None if self.value is None else self.value.isoformat(),
            "decided_by": self.decided_by,
        }


def month_after(today: date, months: int) -> tuple[int, int]:
    year, month_index = divmod(today.year * 12 + today.month - 1 + months, 12)
    return year, month_index + 1


def last_day_of(year: int, month: int) -> int:
    return monthrange(year, month)[1]


def shifted_by_months(today: date, months: int) -> date:
    year, month = month_after(today, months)
    return date(year, month, min(today.day, last_day_of(year, month)))


def day_in_month(today: date, months: int, day: str | None) -> date:
    year, month = month_after(today, months)
    return date(year, month, last_day_of(year, month) if day is None else int(day))


def weekday_in_week(today: date, weeks: int, weekday: int) -> date:
    monday = today - timedelta(days=today.weekday())
    return monday + timedelta(weeks=weeks, days=weekday)


def date_of(part: Mapping[str, Any], today: date) -> date | None:
    if part["iso_year"]:
        return date(int(part["iso_year"]), int(part["iso_month"]), int(part["iso_day"]))
    if part["full_year"]:
        return date(int(part["full_year"]), int(part["full_month"]), int(part["full_day"]))
    if part["named_month"]:
        return date(today.year, int(part["named_month"]), int(part["named_day"]))
    if part["slash_month"]:
        return date(today.year, int(part["slash_month"]), int(part["slash_day"]))
    if part["count"]:
        amount = int(part["count"]) * DIRECTIONS[part["direction"]]
        if part["unit"] in MONTH_UNITS:
            return shifted_by_months(today, amount)
        return today + timedelta(days=amount * DAYS_PER_UNIT[part["unit"]])
    if part["week"]:
        weekday = WEEKDAYS.index(part["week_day"])
        return weekday_in_week(today, PERIOD_OFFSETS[part["week"]], weekday)
    if part["month"]:
        return day_in_month(today, PERIOD_OFFSETS[part["month"]], part["month_day"])
    if part["this_month_end"]:
        return day_in_month(today, 0, None)
    if part["day_word"]:
        return today + timedelta(days=DAY_OFFSETS[part["day_word"]])
    return None


def resolve_by_rules(expression: str, today: date) -> date | None:
    found = list(DATE_EXPRESSION.finditer(expression))
    if len(found) != 1 or UNMODELLED_QUALIFIER.match(expression, found[0].end()):
        return None
    if len(RELATIVE_MENTION.findall(expression)) > 1:
        return None
    try:
        return date_of(found[0].groupdict(), today)
    except (ValueError, OverflowError):
        return None


ISO_EXPRESSION = re.compile(r"\s*([0-9]{4})-([0-9]{2})-([0-9]{2})\s*")


def resolve_by_iso(expression: str, today: date) -> date | None:
    """Rules for any language: the expression is one ISO 8601 date such as 2026-03-01."""
    found = ISO_EXPRESSION.fullmatch(expression)
    if found is None:
        return None
    try:
        return date(*(int(part) for part in found.groups()))
    except ValueError:
        return None


def iso_date(value: Any) -> date | None:
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def answered_date(response: Mapping[str, Any]) -> date | None:
    if DATE_FIELD not in response:
        raise DateInvalid(
            f"blocks/resolve_date/service.py: date: response has no '{DATE_FIELD}' field"
        )
    if response[DATE_FIELD] is None:
        return None
    answered = iso_date(response[DATE_FIELD])
    if answered is None:
        raise DateInvalid(
            "blocks/resolve_date/service.py: date: must be an existing date written as YYYY-MM-DD"
        )
    return answered


async def resolve_by_model(
    ctx: Context,
    model: ModelProvider,
    expression: str,
    today: date,
    prompt: str,
    *,
    attempts: int,
) -> date | None:
    reference = {"today": today.isoformat(), "weekday": today.weekday()}
    request = ModelRequest(prompt or RESOLVE_PROMPT, expression, reference, DATE_SCHEMA)
    return await read_within_attempts(ctx, model, request, answered_date, (DateInvalid,), attempts)
