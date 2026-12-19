import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from tystio.agent.blocks import tool
from tystio.agent.blocks.guardrail import (
    GuardrailCheck,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailResult,
    guardrail,
)
from tystio.agent.blocks.guardrail import baseline as baseline_setting
from tystio.agent.blocks.tool import Offered
from tystio.agent.blocks.tool.service import checked_effect_id
from tystio.agent.kernel.values import json_value
from tystio.agent.sdk import Context, ToolOutcomeUnconfirmed, block

__all__ = ["ToolOutcome", "ToolRun", "run_tool"]

MODULE = "recipes/tool_execution.py"

ToolOutcome = Literal["completed", "not_run", "unconfirmed", "withheld"]

CHECK_FAILED = "check_failed"


@dataclass(frozen=True)
class ToolRun:
    name: str
    outcome: ToolOutcome
    result: Any = None
    input_check: GuardrailResult | None = None
    output_check: GuardrailResult | None = None

    @property
    def completed(self) -> bool:
        return self.outcome == "completed"

    @property
    def may_have_run(self) -> bool:
        return self.outcome != "not_run"

    @property
    def value(self) -> Any:
        checks = [check for check in (self.input_check, self.output_check) if check is not None]
        return {
            "tool": self.name,
            "outcome": self.outcome,
            "result": json_value(self.result) if self.completed else None,
            "findings": [
                {"check": finding.check_id, "reason": finding.reason_code, "stage": check.stage}
                for check in checks
                for finding in check.findings
            ],
        }

    @property
    def evidence(self) -> tuple[Any, ...]:
        return ()


def require_consistent_arguments(
    tools: Mapping[str, Offered], name: str, effect_id: str | None, arguments: Mapping[str, Any]
) -> None:
    if name not in tools:
        raise ValueError(f"{MODULE}: name: '{name}' is not one of the offered tools")
    checked_effect_id(MODULE, tools[name], effect_id)
    if not isinstance(arguments, Mapping):
        raise ValueError(f"{MODULE}: arguments: must be a mapping of argument names")


@block(
    role="tool_execution",
    description="Check a tool call, run it once through the journal and check what it returned",
    settings=[baseline_setting],
)
async def run_tool(
    ctx: Context,
    tools: Mapping[str, Offered],
    name: str,
    arguments: Mapping[str, Any],
    *,
    effect_id: str | None = None,
    input_checks: Sequence[GuardrailCheck] = (),
    output_checks: Sequence[GuardrailCheck] = (),
    baseline: Sequence[GuardrailCheck] = (),
) -> ToolRun:
    """``baseline`` and the profile's ``guardrail.baseline`` check both the call and its result."""
    require_consistent_arguments(tools, name, effect_id, arguments)
    asked = None
    if input_checks or baseline:
        subject = {"tool": name, "arguments": json_value(arguments)}
        asked = await guardrail(ctx, subject, input_checks, stage="tool_input", baseline=baseline)
        if not asked.allowed:
            ctx.annotate("tool", "not_run")
            return ToolRun(name, "not_run", None, asked)
    try:
        result = await tool.dispatch(ctx, tools, name, effect_id=effect_id, arguments=arguments)
    except ToolOutcomeUnconfirmed:
        ctx.annotate("tool", "unconfirmed")
        return ToolRun(name, "unconfirmed", None, asked)
    answered = None
    if output_checks or baseline:
        answered = await _output_checked(ctx, result, output_checks, baseline)
        if not answered.allowed:
            ctx.annotate("tool", "withheld")
            return ToolRun(name, "withheld", None, asked, answered)
    ctx.annotate("tool", "completed")
    return ToolRun(name, "completed", result, asked, answered)


async def _output_checked(
    ctx: Context,
    result: Any,
    output_checks: Sequence[GuardrailCheck],
    baseline: Sequence[GuardrailCheck],
) -> GuardrailResult:
    """The tool already ran: a check that raises withholds the result instead of hiding that."""
    try:
        return await guardrail(
            ctx, json_value(result), output_checks, stage="tool_output", baseline=baseline
        )
    except Exception:  # withheld; the cause is logged and annotated
        logging.getLogger(__name__).warning(
            f"{MODULE}: output check failed after the tool ran", exc_info=True
        )
        ctx.annotate("output_check", CHECK_FAILED)
        failed = GuardrailFinding("guardrail", CHECK_FAILED, GuardrailDecision.BLOCK)
        return GuardrailResult(GuardrailDecision.BLOCK, (failed,), "tool_output")
