from typing import Any

import pytest

from block_fakes import EventLog, running
from motif.agent.blocks.guardrail import GuardrailDecision, length_check, pattern_check
from motif.agent.blocks.mask_pii import PiiVerifier
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.recipes.tool_execution import run_tool
from motif.agent.sdk import (
    Context,
    EffectIdConflict,
    EffectState,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    ToolOutcomeUnconfirmed,
    agent,
    block,
    register,
)

refunds: list[str] = []


@register("payments", "refund", key_scope="explicit")
async def refund(order_id: str, amount: str) -> dict[str, Any]:
    refunds.append(order_id)
    return {"order_id": order_id, "refunded": amount, "contact": "kim@example.com"}


@register("payments", "lookup", key_scope="explicit")
async def lookup(order_id: str) -> dict[str, Any]:
    return {"order_id": order_id, "status": "paid"}


TOOLS: dict[str, Any] = {"refund": refund, "lookup": lookup}
NO_BIG_AMOUNTS = pattern_check(
    "amount-limit",
    [r"^\d{4,}$"],
    reason_code="needs_approval",
    decision=GuardrailDecision.REVIEW,
)
NO_EMAIL = pattern_check("no-email", [r"@example\.com"], reason_code="pii_in_output")


async def test_an_allowed_call_runs_once_and_its_result_is_released() -> None:
    refunds.clear()

    @agent(requires=["tool.no_pii"])
    async def act(ctx: Context) -> ReleaseResult:
        run = await run_tool(
            ctx,
            TOOLS,
            "lookup",
            {"order_id": "A-1"},
            effect_id="lookup-A-1",
            input_checks=[NO_BIG_AMOUNTS],
        )
        return await ctx.release(run.value, evidence=run.evidence)

    runtime = Runtime.development(
        registered=[lookup], agents=[act], verifiers=[PiiVerifier("tool.no_pii")]
    )
    async with runtime.run("lookup") as ctx:
        result = await act(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {
        "tool": "lookup",
        "outcome": "completed",
        "result": {"order_id": "A-1", "status": "paid"},
        "findings": [],
    }


async def test_an_input_check_that_asks_for_review_stops_the_call_before_it_runs() -> None:
    refunds.clear()
    log = EventLog()
    async with running(registered=[refund], log=log) as ctx:
        run = await run_tool(
            ctx,
            TOOLS,
            "refund",
            {"order_id": "A-2", "amount": "5000"},
            effect_id="refund-A-2",
            input_checks=[NO_BIG_AMOUNTS],
        )
    assert run.outcome == "not_run" and not run.may_have_run and refunds == []
    assert run.value["findings"] == [
        {"check": "amount-limit", "reason": "needs_approval", "stage": "tool_input"}
    ]
    assert {"role": "tool_execution", "tool": "not_run"} in log.block_annotations()


async def test_an_output_check_withholds_the_result_but_reports_that_the_tool_ran() -> None:
    refunds.clear()
    async with running(registered=[refund]) as ctx:
        run = await run_tool(
            ctx,
            TOOLS,
            "refund",
            {"order_id": "A-3", "amount": "10"},
            effect_id="refund-A-3",
            output_checks=[NO_EMAIL, length_check(maximum=10_000)],
        )
    assert run.outcome == "withheld" and run.may_have_run and refunds == ["A-3"]
    assert run.value["result"] is None
    assert run.result["refunded"] == "10"


async def test_the_same_effect_id_twice_does_not_refund_twice() -> None:
    refunds.clear()
    async with running(registered=[refund]) as ctx:
        await run_tool(ctx, TOOLS, "refund", {"order_id": "A-4", "amount": "1"}, effect_id="r-4")
        with pytest.raises(EffectIdConflict):
            await run_tool(
                ctx, TOOLS, "refund", {"order_id": "A-4", "amount": "1"}, effect_id="r-4"
            )
    assert refunds == ["A-4"]


@block
async def lost_reply(ctx: Context, order_id: str) -> str:
    raise ToolOutcomeUnconfirmed(f"refund-{order_id}", EffectState.UNKNOWN)


async def test_an_unconfirmed_outcome_is_reported_as_such_and_never_as_success() -> None:
    async with running() as ctx:
        run = await run_tool(
            ctx, {"refund": lost_reply}, "refund", {"order_id": "A-9"}, effect_id="r-9"
        )
    assert run.outcome == "unconfirmed" and run.may_have_run and not run.completed
    assert run.value["result"] is None


async def test_an_unregistered_tool_route_is_denied() -> None:
    async with running(registered=[refund]) as ctx:
        with pytest.raises(MediationDenied):
            await run_tool(ctx, TOOLS, "lookup", {"order_id": "A-5"}, effect_id="l-5")


@pytest.mark.parametrize(
    ("name", "effect_id", "arguments", "message"),
    [
        ("delete", "e", {}, "name: 'delete' is not one of the offered tools"),
        ("lookup", "", {"order_id": "x"}, "effect_id: give the id"),
        ("lookup", "e", ["x"], "arguments: must be a mapping"),
    ],
)
async def test_inconsistent_arguments_are_refused(
    name: str, effect_id: str, arguments: Any, message: str
) -> None:
    async with running(registered=[lookup]) as ctx:
        with pytest.raises(ValueError, match=message):
            await run_tool(ctx, TOOLS, name, arguments, effect_id=effect_id)
