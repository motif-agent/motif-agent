from datetime import date, datetime

from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.resolve_date.service import (
    DateRules,
    ResolvedDate,
    resolve_by_iso,
    resolve_by_model,
)
from motif.agent.blocks.resolve_date.settings import rules as rules_setting
from motif.agent.sdk import Context, block


def require_consistent_arguments(
    expression: str,
    today: date,
    model: ModelProvider | None,
    prompt: str | None,
    attempts: int,
    rules: DateRules | None = None,
) -> None:
    if not expression.strip():
        raise ValueError("blocks/resolve_date/block.py: expression: must not be empty")
    if isinstance(today, datetime):
        raise ValueError("blocks/resolve_date/block.py: today: must be a date without a time")
    if prompt is not None and model is None:
        raise ValueError("blocks/resolve_date/block.py: prompt: is only used with a model")
    if rules is not None and not callable(rules):
        raise ValueError(
            "blocks/resolve_date/block.py: rules: must be a function of the expression and today"
        )
    require_attempts(attempts, "blocks/resolve_date/block.py")


@block(
    role="resolve_date",
    description="Resolve a date expression to a date",
    settings=[rules_setting],
)
async def resolve_date(
    ctx: Context,
    expression: str,
    *,
    today: date,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
    rules: DateRules | None = None,
) -> ResolvedDate:
    """Read ``expression`` with ``rules`` first, then ask ``model`` if the rules pass.

    ``rules`` come from a language pack, such as ``motif.packs.ko.date.resolve``, given here
    or by the runtime's profile (``date.rules``). Left out of both, only an ISO 8601 date such
    as 2026-03-01 is read by rules (``resolve_by_iso``).
    """
    require_consistent_arguments(expression, today, model, prompt, attempts, rules)
    resolved = (rules or resolve_by_iso)(expression, today)
    if resolved is not None or model is None:
        return ResolvedDate(resolved, "rules")
    answered = await resolve_by_model(
        ctx, model, expression, today, prompt or "", attempts=attempts
    )
    return ResolvedDate(answered, "model")
