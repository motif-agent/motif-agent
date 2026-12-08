from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.guardrail.service import (
    STAGES,
    GuardrailCheck,
    GuardrailDecision,
    GuardrailResult,
    Stage,
    checked,
)
from motif.agent.blocks.guardrail.settings import baseline as baseline_setting
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, call_model
from motif.agent.sdk import Context, block


def require_consistent_arguments(checks: Sequence[GuardrailCheck], stage: Stage) -> None:
    if not checks:
        raise ValueError("blocks/guardrail/block.py: checks: must not be empty (with baseline)")
    if not all(callable(check) for check in checks):
        raise ValueError("blocks/guardrail/block.py: checks: every check must be callable")
    if stage not in STAGES:
        raise ValueError(
            f"blocks/guardrail/block.py: stage: must be one of {', '.join(sorted(STAGES))}"
        )


def _distinct(checks: Sequence[GuardrailCheck]) -> tuple[GuardrailCheck, ...]:
    kept: list[GuardrailCheck] = []
    for check in checks:
        if not any(check is held for held in kept):
            kept.append(check)
    return tuple(kept)


@block(
    role="guardrail",
    description="Judge whether a step is appropriate and safe (ALLOW/REVISE/REVIEW/BLOCK)",
    settings=[baseline_setting],
)
async def guardrail(
    ctx: Context,
    subject: Any,
    checks: Sequence[GuardrailCheck],
    *,
    stage: Stage,
    baseline: Sequence[GuardrailCheck] = (),
) -> GuardrailResult:
    """Run ``checks``, ``baseline`` and then ``guardrail.baseline``, which a caller cannot drop."""
    checks = _distinct((*checks, *baseline))
    require_consistent_arguments(checks, stage)

    async def ask(judge: ModelProvider, request: ModelRequest) -> Mapping[str, Any]:
        return await call_model(ctx, judge, request)

    result = await checked(subject, stage, checks, ask)
    ctx.annotate("stage", stage)
    ctx.annotate("decision", result.decision.value)
    if result.decision is GuardrailDecision.BLOCK:
        ctx.annotate("stopped_by", result.findings[-1].check_id)
    return result
