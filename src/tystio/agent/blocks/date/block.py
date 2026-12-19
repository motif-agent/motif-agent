from datetime import date, datetime

from tystio.agent.blocks.common import require_bounded_text
from tystio.agent.blocks.date.service import (
    DateRules,
    ResolvedDate,
    resolve_by_iso,
    resolve_by_model,
)
from tystio.agent.blocks.date.service import rules as rules_setting
from tystio.agent.blocks.repository.model import ModelProvider, require_attempts
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.sdk import Context, block

MODULE = "blocks/date/block.py"


def require_consistent_arguments(
    expression: str,
    today: date,
    model: ModelProvider | None,
    prompt: str | None,
    *,
    attempts: int,
    rules: DateRules | None,
) -> None:
    require_nonempty_text(MODULE, "expression", expression)
    require_bounded_text(MODULE, "expression", expression)
    if isinstance(today, datetime):
        raise ValueError(f"{MODULE}: today: must be a date without a time")
    if prompt is not None and model is None:
        raise ValueError(f"{MODULE}: prompt: is only used with a model")
    if rules is not None and not callable(rules):
        raise ValueError(f"{MODULE}: rules: must be a function of the expression and today")
    require_attempts(attempts, MODULE)


@block(
    role="date.resolve",
    description="Resolve a date expression to a date",
    settings=[rules_setting],
)
async def resolve(
    ctx: Context,
    expression: str,
    *,
    today: date,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
    rules: DateRules | None = None,
) -> ResolvedDate:
    """Rules first (``rules``, ``date.rules`` or ISO dates), then ``model`` if they give None."""
    require_consistent_arguments(expression, today, model, prompt, attempts=attempts, rules=rules)
    resolved = (rules or resolve_by_iso)(expression, today)
    if resolved is not None or model is None:
        return ResolvedDate(resolved, "rules")
    answered = await resolve_by_model(
        ctx, model, expression, today, prompt=prompt, attempts=attempts
    )
    return ResolvedDate(answered, "model")
