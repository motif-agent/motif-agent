import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from tystio.agent.blocks.common import BlockInvalid
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from tystio.agent.sdk import Context
from tystio.agent.sdk.profile import Setting

MODULE = "blocks/date/service.py"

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


def iso_date(value: Any) -> date | None:
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def resolve_by_iso(expression: str, today: date) -> date | None:
    """Rules for any language: only a whole ISO 8601 date such as 2026-03-01."""
    return iso_date(expression.strip())


def answered_date(response: Mapping[str, Any]) -> date | None:
    if DATE_FIELD not in response:
        raise DateInvalid(f"{MODULE}: date: response has no '{DATE_FIELD}' field")
    if response[DATE_FIELD] is None:
        return None
    answered = iso_date(response[DATE_FIELD])
    if answered is None:
        raise DateInvalid(f"{MODULE}: date: must be an existing date written as YYYY-MM-DD")
    return answered


async def resolve_by_model(
    ctx: Context,
    model: ModelProvider,
    expression: str,
    today: date,
    *,
    prompt: str | None,
    attempts: int,
) -> date | None:
    reference = {"today": today.isoformat(), "weekday": today.weekday()}
    request = ModelRequest(prompt or RESOLVE_PROMPT, expression, reference, DATE_SCHEMA)
    return await read_within_attempts(
        ctx, model, request, answered_date, rejections=(DateInvalid,), attempts=attempts
    )


def require_rules(value: DateRules) -> None:
    if not callable(value):
        raise ValueError(f"{MODULE}: rules: must be a function of the expression and today")


rules: Setting[DateRules] = Setting("date.rules", check=require_rules)
