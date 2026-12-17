from typing import Any

import pytest

from block_fakes import EventLog, running, scripted
from motif.agent.blocks import guardrail, tool
from motif.agent.blocks.guardrail import (
    GUARDRAIL_REFUSED,
    GuardrailDecision,
    LengthCheck,
    ModelCheck,
    PatternCheck,
)
from motif.agent.blocks.pii import PiiVerifier
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.recipes.tool_execution import run_tool
from motif.agent.sdk import (
    Context,
    EffectIdConflict,
    EffectState,
    Profile,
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
NO_BIG_AMOUNTS = PatternCheck(
    "amount-limit",
    [r"^\d{4,}$"],
    reason_code="needs_approval",
    decision=GuardrailDecision.REVIEW,
)
NO_EMAIL = PatternCheck("no-email", [r"@example\.com"], reason_code="pii_in_output")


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
            output_checks=[NO_EMAIL, LengthCheck(maximum=10_000)],
        )
    assert run.outcome == "withheld" and run.may_have_run and refunds == ["A-3"]
    assert run.value["result"] is None and run.result is None


class Broken:
    check_id = "broken"

    async def __call__(self, subject: Any, stage: Any, ask: Any) -> Any:
        raise RuntimeError("detector unavailable")


async def test_an_output_check_that_fails_after_the_tool_ran_withholds_the_result() -> None:
    refunds.clear()
    async with running(registered=[refund]) as ctx:
        run = await run_tool(
            ctx,
            TOOLS,
            "refund",
            {"order_id": "A-5", "amount": "10"},
            effect_id="refund-A-5",
            output_checks=[Broken()],
        )
    assert run.outcome == "withheld" and run.may_have_run and refunds == ["A-5"]
    assert run.result is None
    assert run.value["findings"] == [
        {"check": "guardrail", "reason": "check_failed", "stage": "tool_output"}
    ]


async def test_an_input_check_that_fails_stops_the_call_before_it_runs() -> None:
    refunds.clear()
    async with running(registered=[refund]) as ctx:
        with pytest.raises(RuntimeError):
            await run_tool(
                ctx,
                TOOLS,
                "refund",
                {"order_id": "A-10", "amount": "10"},
                effect_id="refund-A-10",
                input_checks=[Broken()],
            )
    assert refunds == []


async def test_the_profile_baseline_stops_a_call_that_names_no_checks() -> None:
    refunds.clear()
    profile = Profile("policy", {guardrail.baseline: (NO_BIG_AMOUNTS,)})
    async with running(registered=[refund], profile=profile) as ctx:
        run = await run_tool(
            ctx, TOOLS, "refund", {"order_id": "A-6", "amount": "5000"}, effect_id="refund-A-6"
        )
    assert run.outcome == "not_run" and refunds == []
    assert run.value["findings"] == [
        {"check": "amount-limit", "reason": "needs_approval", "stage": "tool_input"}
    ]


async def test_the_profile_baseline_stops_a_tool_called_without_run_tool() -> None:
    refunds.clear()
    profile = Profile("policy", {guardrail.baseline: (NO_BIG_AMOUNTS,)})
    async with running(registered=[refund], profile=profile) as ctx:
        with pytest.raises(ToolOutcomeUnconfirmed) as dispatched:
            await tool.dispatch(
                ctx,
                TOOLS,
                "refund",
                arguments={"order_id": "A-11", "amount": "5000"},
                effect_id="refund-A-11",
            )
        with pytest.raises(ToolOutcomeUnconfirmed) as called:
            await ctx.tool(refund, order_id="A-12", amount="5000", effect_id="refund-A-12")
        await ctx.tool(refund, order_id="A-13", amount="10", effect_id="refund-A-13")
    for refused in (dispatched.value, called.value):
        assert refused.state is EffectState.FAILED
        cause = refused.__cause__
        assert isinstance(cause, MediationDenied)
        assert cause.reason == f"{GUARDRAIL_REFUSED}:amount-limit"
    assert refunds == ["A-13"]


async def test_a_model_check_in_the_profile_baseline_is_left_to_run_tool() -> None:
    refunds.clear()
    judge = ModelCheck("judge", scripted({}, name="judge").provider)
    profile = Profile("policy", {guardrail.baseline: (judge,)})
    async with running(registered=[refund], profile=profile) as ctx:
        await ctx.tool(refund, order_id="A-14", amount="10", effect_id="refund-A-14")
    assert refunds == ["A-14"]


async def test_the_profile_baseline_checks_a_result_when_only_input_checks_are_named() -> None:
    refunds.clear()
    profile = Profile("policy", {guardrail.baseline: (NO_EMAIL,)})
    async with running(registered=[refund], profile=profile) as ctx:
        run = await run_tool(
            ctx,
            TOOLS,
            "refund",
            {"order_id": "A-7", "amount": "10"},
            effect_id="refund-A-7",
            input_checks=[NO_BIG_AMOUNTS],
        )
    assert run.outcome == "withheld" and refunds == ["A-7"]
    assert run.value["findings"] == [
        {"check": "no-email", "reason": "pii_in_output", "stage": "tool_output"}
    ]


async def test_a_baseline_given_by_the_caller_checks_the_call_and_its_result() -> None:
    refunds.clear()
    async with running(registered=[refund]) as ctx:
        run = await run_tool(
            ctx,
            TOOLS,
            "refund",
            {"order_id": "A-8", "amount": "10"},
            effect_id="refund-A-8",
            baseline=[NO_EMAIL],
        )
    assert run.outcome == "withheld" and refunds == ["A-8"]
    assert run.input_check is not None and run.input_check.allowed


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
    raise ToolOutcomeUnconfirmed(f"refund-{order_id}", EffectState.UNKNOWN, module="test")


async def test_an_unconfirmed_outcome_is_reported_as_such_and_never_as_success() -> None:
    async with running() as ctx:
        run = await run_tool(ctx, {"refund": lost_reply}, "refund", {"order_id": "A-9"})
    assert run.outcome == "unconfirmed" and run.may_have_run and not run.completed
    assert run.value["result"] is None


async def test_an_effect_id_for_a_block_is_refused() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="effect_id: is only used with a registered tool"):
            await run_tool(
                ctx, {"refund": lost_reply}, "refund", {"order_id": "A-9"}, effect_id="r-9"
            )


async def test_an_unregistered_tool_route_is_denied() -> None:
    async with running(registered=[refund]) as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await run_tool(ctx, TOOLS, "lookup", {"order_id": "A-5"}, effect_id="l-5")


@pytest.mark.parametrize(
    ("name", "effect_id", "arguments", "message"),
    [
        ("delete", "e", {}, "name: 'delete' is not one of the offered tools"),
        ("lookup", "", {"order_id": "x"}, "effect_id: must be a non-empty string when given"),
        ("lookup", "e", ["x"], "arguments: must be a mapping"),
    ],
)
async def test_inconsistent_arguments_are_refused(
    name: str, effect_id: str, arguments: Any, message: str
) -> None:
    async with running(registered=[lookup]) as ctx:
        with pytest.raises(ValueError, match=message):
            await run_tool(ctx, TOOLS, name, arguments, effect_id=effect_id)
