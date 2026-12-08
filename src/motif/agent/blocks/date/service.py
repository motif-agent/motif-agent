import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from motif.agent.blocks.common import BlockInvalid
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from motif.agent.sdk import Context
from motif.agent.sdk.profile import Setting

DecidedBy = Literal["rules", "model"]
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


ISO_EXPRESSION = re.compile(r"\s*([0-9]{4})-([0-9]{2})-([0-9]{2})\s*")


def resolve_by_iso(expression: str, today: date) -> date | None:
    """Rules for any language: only a whole ISO 8601 date such as 2026-03-01."""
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
        raise DateInvalid(f"blocks/date/service.py: date: response has no '{DATE_FIELD}' field")
    if response[DATE_FIELD] is None:
        return None
    answered = iso_date(response[DATE_FIELD])
    if answered is None:
        raise DateInvalid(
            "blocks/date/service.py: date: must be an existing date written as YYYY-MM-DD"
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


def require_rules(value: DateRules) -> None:
    if not callable(value):
        raise ValueError("blocks/date/service.py: must be a function of the expression and today")


rules: Setting[DateRules] = Setting("date.rules", check=require_rules)
