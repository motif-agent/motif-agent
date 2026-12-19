import json
import warnings
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from multi_agent_support import counting
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.sdk import (
    Context,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkWarning,
    SecurityConfig,
    Snapshot,
    Verdict,
    VerificationResult,
    VirtualClock,
    agent,
    verifier,
)
from tystio.agent.sdk.execution.development import declared_registry


def runtime_of(
    agents: Sequence[Any], verifiers: Sequence[Any], scope: str = "agent", clock: Any = None
) -> Runtime:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.local(
            registry=declared_registry(agents, verifiers),
            verifiers=verifiers,
            policy_layers=[PolicyLayer("development")],
            security=SecurityConfig.development(),
            agents=agents,
            policy_scope=scope,  # type: ignore[arg-type]
            clock=clock,
        )


@agent(requires=["x.ok"])
async def checked_child(ctx: Context) -> ReleaseResult:
    return await ctx.release({"a": 1})


@agent(requires=["x.ok"])
async def same_value_parent(ctx: Context) -> ReleaseResult:
    await checked_child(ctx)
    return await ctx.release({"a": 1})


@agent(requires=["x.ok"])
async def changed_value_parent(ctx: Context) -> ReleaseResult:
    await checked_child(ctx)
    return await ctx.release({"a": 2})


@agent
async def unrequiring_parent(ctx: Context) -> ReleaseResult:
    await checked_child(ctx)
    return await ctx.release({"a": 1})


async def test_a_parent_releasing_the_childs_value_reuses_its_receipt() -> None:
    calls: list[str] = []
    runtime = runtime_of([checked_child, same_value_parent], [counting("x.ok", calls)])
    async with runtime.run("run-1") as ctx:
        result = await same_value_parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok"]


async def test_union_scope_keeps_running_the_verifier_again() -> None:
    calls: list[str] = []
    runtime = runtime_of(
        [checked_child, same_value_parent], [counting("x.ok", calls)], scope="union"
    )
    async with runtime.run("run-1") as ctx:
        result = await same_value_parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok", "x.ok"]


async def test_a_changed_value_does_not_use_the_merged_receipt() -> None:
    calls: list[str] = []

    def only_one(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        calls.append("run")
        verdict = Verdict.PASS if json.loads(subject.content) == {"a": 1} else Verdict.FAIL
        return VerificationResult(verdict)

    checker = verifier("x.ok", verifier_id="x-ok")(only_one)
    runtime = runtime_of([checked_child, changed_value_parent], [checker])
    async with runtime.run("run-1") as ctx:
        result = await changed_value_parent(ctx)
    assert result.decision is not ReleaseDecision.RELEASE
    assert calls == ["run", "run"]


async def test_a_dimension_the_parent_does_not_require_is_ignored() -> None:
    calls: list[str] = []
    runtime = runtime_of([checked_child, unrequiring_parent], [counting("x.ok", calls)])
    async with runtime.run("run-1") as ctx:
        result = await unrequiring_parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok"]


async def test_a_merged_receipt_that_expires_before_the_parent_releases_is_checked_again() -> None:
    calls: list[str] = []
    clock = VirtualClock()

    @agent(requires=["x.ok"])
    async def later_parent(ctx: Context) -> ReleaseResult:
        await checked_child(ctx)
        clock.advance(timedelta(minutes=10))
        return await ctx.release({"a": 1})

    runtime = runtime_of([checked_child, later_parent], [counting("x.ok", calls)], clock=clock)
    async with runtime.run("run-1") as ctx:
        result = await later_parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok", "x.ok"]


async def test_an_expired_receipt_is_not_merged_and_the_check_runs_again() -> None:
    calls: list[str] = []
    clock = VirtualClock()

    @agent(requires=["x.ok"])
    async def slow_child(ctx: Context) -> ReleaseResult:
        result = await ctx.release({"a": 1})
        clock.advance(timedelta(minutes=10))
        return result

    @agent(requires=["x.ok"])
    async def parent(ctx: Context) -> ReleaseResult:
        await slow_child(ctx)
        return await ctx.release({"a": 1})

    runtime = runtime_of([slow_child, parent], [counting("x.ok", calls)], clock=clock)
    async with runtime.run("run-1") as ctx:
        result = await parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok", "x.ok"]


async def test_receipts_travel_up_through_each_level_that_released_the_value() -> None:
    calls: list[str] = []

    @agent(requires=["x.ok"])
    async def middle(ctx: Context) -> ReleaseResult:
        await checked_child(ctx)
        return await ctx.release({"a": 1})

    @agent(requires=["x.ok"])
    async def top(ctx: Context) -> ReleaseResult:
        await middle(ctx)
        return await ctx.release({"a": 1})

    runtime = runtime_of([checked_child, middle, top], [counting("x.ok", calls)])
    async with runtime.run("run-1") as ctx:
        result = await top(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok"]


async def test_a_level_that_never_released_passes_nothing_up() -> None:
    calls: list[str] = []

    @agent(requires=["x.ok"])
    async def silent_middle(ctx: Context) -> None:
        await checked_child(ctx)

    @agent(requires=["x.ok"])
    async def top(ctx: Context) -> ReleaseResult:
        await silent_middle(ctx)
        return await ctx.release({"a": 1})

    runtime = runtime_of([checked_child, silent_middle, top], [counting("x.ok", calls)])
    async with runtime.run("run-1") as ctx:
        result = await top(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok", "x.ok"]


async def test_a_failed_verdict_is_reused_as_a_failure_too() -> None:
    calls: list[str] = []
    runtime = runtime_of(
        [checked_child, same_value_parent], [counting("x.ok", calls, Verdict.FAIL)]
    )
    async with runtime.run("run-1") as ctx:
        result = await same_value_parent(ctx)
    assert result.decision is not ReleaseDecision.RELEASE
    assert calls == ["x.ok"]


async def test_a_block_between_the_agents_does_not_hide_the_receipt() -> None:
    from tystio.agent.sdk import block

    calls: list[str] = []

    @block
    async def middle_block(ctx: Context) -> ReleaseResult:
        return await checked_child(ctx)

    @agent(requires=["x.ok"])
    async def parent(ctx: Context) -> ReleaseResult:
        await middle_block(ctx)
        return await ctx.release({"a": 1})

    runtime = runtime_of([checked_child, parent], [counting("x.ok", calls)])
    async with runtime.run("run-1") as ctx:
        result = await parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["x.ok"]
