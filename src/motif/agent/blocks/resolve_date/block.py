from datetime import date, datetime

from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.resolve_date.service import ResolvedDate, resolve_by_model, resolve_by_rules
from motif.agent.sdk import Context, block


def require_consistent_arguments(
    expression: str, today: date, model: ModelProvider | None, prompt: str | None, attempts: int
) -> None:
    if not expression.strip():
        raise ValueError("blocks/resolve_date/block.py: expression: must not be empty")
    if isinstance(today, datetime):
        raise ValueError("blocks/resolve_date/block.py: today: must be a date without a time")
    if prompt is not None and model is None:
        raise ValueError("blocks/resolve_date/block.py: prompt: is only used with a model")
    require_attempts(attempts, "blocks/resolve_date/block.py")


@block(role="resolve_date", description="Resolve a Korean date expression to a date")
async def resolve_date(
    ctx: Context,
    expression: str,
    *,
    today: date,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
) -> ResolvedDate:
    require_consistent_arguments(expression, today, model, prompt, attempts)
    resolved = resolve_by_rules(expression, today)
    if resolved is not None or model is None:
        return ResolvedDate(resolved, "rules")
    answered = await resolve_by_model(
        ctx, model, expression, today, prompt or "", attempts=attempts
    )
    return ResolvedDate(answered, "model")
