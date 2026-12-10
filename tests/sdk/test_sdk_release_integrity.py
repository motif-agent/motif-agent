import time
import warnings
from collections import namedtuple
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from motif.agent.core.assurance.receipt import Receipt
from motif.agent.core.audit import AuditEventType
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import wall_clock
from motif.agent.sdk import (
    Context,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkError,
    SdkWarning,
    SecurityConfig,
    Snapshot,
    Verdict,
    VerificationResult,
    agent,
    verifier,
)
from motif.agent.sdk.agents.agent_calls import MAX_RESULT_DEPTH, adopt_receipts
from motif.agent.sdk.execution.development import declared_registry
from motif.agent.sdk.execution.scopes import RECENT_LIMIT, ReceiptShelf, Recent
from multi_agent_support import Recorded, counting

Pair = namedtuple("Pair", ["first", "second"])


def runtime_of(
    agents: Sequence[Any],
    verifiers: Sequence[Any],
    *,
    scope: str = "agent",
    audit: Recorded | None = None,
    clock: Any = None,
) -> Runtime:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.local(
            registry=declared_registry(agents, verifiers),
            verifiers=verifiers,
            policy_layers=[PolicyLayer("development")],
            security=SecurityConfig.development(),
            agents=agents,
            audit=audit,
            policy_scope=cast(Any, scope),
            clock=clock,
        )


def grounded(calls: list[int]) -> Any:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        calls.append(len(evidence))
        return VerificationResult(Verdict.PASS)

    return verifier("safe.grounded", verifier_id="grounded", needs_evidence=True)(check)


@agent
async def unchecked_child(ctx: Context, text: str = "unchecked") -> ReleaseResult:
    return await ctx.release({"text": text})


@agent(requires=["safe.ok"])
async def forwarding_parent(ctx: Context) -> ReleaseResult:
    return await unchecked_child(ctx)


async def test_a_requiring_agent_does_not_forward_a_childs_release_unjudged() -> None:
    calls: list[str] = []
    audit = Recorded()
    runtime = runtime_of(
        [unchecked_child, forwarding_parent],
        [counting("safe.ok", calls, Verdict.FAIL)],
        audit=audit,
    )
    async with runtime.run("run-1") as ctx:
        result = await forwarding_parent(ctx)
        assert ctx.last_release is result
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == "failed:safe.ok"
    assert result.content is None
    assert calls == ["safe.ok"]
    decided = audit.of(AuditEventType.RELEASE_DECIDED)
    assert [e.decision for e in decided] == ["release", "block"]
    assert decided[-1].attributes["required_dimensions"] == "safe.ok"
    assert audit.of(AuditEventType.RUN_COMPLETED)[-1].decision == "block"


async def test_union_scope_keeps_forwarding_the_result_it_already_judged() -> None:
    calls: list[str] = []
    audit = Recorded()
    runtime = runtime_of(
        [unchecked_child, forwarding_parent],
        [counting("safe.ok", calls, Verdict.FAIL)],
        scope="union",
        audit=audit,
    )
    async with runtime.run("run-1") as ctx:
        result = await forwarding_parent(ctx)
    assert result.decision is ReleaseDecision.BLOCK
    assert len(audit.of(AuditEventType.RELEASE_DECIDED)) == 1


async def test_releases_nested_in_containers_are_judged_by_the_returning_agent() -> None:
    calls: list[str] = []

    @agent(requires=["safe.ok"])
    async def collecting_parent(ctx: Context) -> Any:
        first = await unchecked_child(ctx, "one")
        second = await unchecked_child(ctx, "two")
        return {
            "listed": [first, 7],
            "paired": Pair(second, "kept"),
            "deep": ({"again": [first]},),
            "plain": "text",
        }

    runtime = runtime_of(
        [unchecked_child, collecting_parent], [counting("safe.ok", calls, Verdict.FAIL)]
    )
    async with runtime.run("run-1") as ctx:
        result = await collecting_parent(ctx)
    assert result["listed"][0].decision is ReleaseDecision.BLOCK
    assert result["listed"][1] == 7
    assert isinstance(result["paired"], Pair)
    assert result["paired"].first.decision is ReleaseDecision.BLOCK
    assert result["paired"].second == "kept"
    assert result["deep"][0]["again"][0] is result["listed"][0]
    assert result["plain"] == "text"
    assert calls == ["safe.ok", "safe.ok"]


async def test_a_release_decided_in_the_agents_own_scope_is_returned_untouched() -> None:
    calls: list[str] = []
    audit = Recorded()
    seen: dict[str, Any] = {}

    @agent(requires=["safe.ok"])
    async def own_parent(ctx: Context) -> Any:
        seen["own"] = await ctx.release({"own": True})
        seen["returned"] = [seen["own"], (seen["own"],)]
        return seen["returned"]

    runtime = runtime_of([own_parent], [counting("safe.ok", calls)], audit=audit)
    async with runtime.run("run-1") as ctx:
        result = await own_parent(ctx)
    assert result is seen["returned"]
    assert result[0] is seen["own"]
    assert result[0].decision is ReleaseDecision.RELEASE
    assert len(audit.of(AuditEventType.RELEASE_DECIDED)) == 1
    assert calls == ["safe.ok"]


async def test_a_withheld_child_result_is_returned_as_it_is() -> None:
    calls: list[str] = []
    audit = Recorded()
    seen: dict[str, Any] = {}

    @agent(requires=["child.ok"])
    async def failing_child(ctx: Context) -> ReleaseResult:
        withheld = seen["child"] = await ctx.release({"text": "bad"})
        return withheld

    @agent(requires=["safe.ok"])
    async def parent(ctx: Context) -> ReleaseResult:
        return await failing_child(ctx)

    runtime = runtime_of(
        [failing_child, parent],
        [counting("child.ok", calls, Verdict.FAIL), counting("safe.ok", calls)],
        audit=audit,
    )
    async with runtime.run("run-1") as ctx:
        result = await parent(ctx)
    assert result is seen["child"]
    assert result.reason == "failed:child.ok"
    assert calls == ["child.ok"]
    assert len(audit.of(AuditEventType.RELEASE_DECIDED)) == 1


async def test_judging_a_childs_release_reuses_the_checks_the_child_already_ran() -> None:
    calls: list[str] = []

    @agent(requires=["a.ok"])
    async def checked_child(ctx: Context) -> ReleaseResult:
        return await ctx.release({"text": "checked"})

    @agent(requires=["a.ok", "b.ok"])
    async def stricter_parent(ctx: Context) -> ReleaseResult:
        return await checked_child(ctx)

    runtime = runtime_of(
        [checked_child, stricter_parent], [counting("a.ok", calls), counting("b.ok", calls)]
    )
    async with runtime.run("run-1") as ctx:
        result = await stricter_parent(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {"text": "checked"}
    assert calls == ["a.ok", "b.ok"]


async def test_an_agent_without_requirements_forwards_a_childs_release_unchanged() -> None:
    audit = Recorded()
    seen: dict[str, Any] = {}

    @agent
    async def child(ctx: Context) -> ReleaseResult:
        free = seen["child"] = await ctx.release({"text": "free"})
        return free

    @agent
    async def plain_parent(ctx: Context) -> ReleaseResult:
        return await child(ctx)

    runtime = runtime_of([child, plain_parent], [], audit=audit)
    async with runtime.run("run-1") as ctx:
        result = await plain_parent(ctx)
    assert result is seen["child"]
    assert len(audit.of(AuditEventType.RELEASE_DECIDED)) == 1


async def test_delegated_releases_are_judged_by_the_delegating_agent() -> None:
    calls: list[str] = []
    audit = Recorded()

    @agent
    async def worker(ctx: Context, index: int) -> ReleaseResult:
        return await ctx.release({"index": index})

    @agent(requires=["never.ok"], delegates_to=[worker])
    async def boss(ctx: Context) -> list[ReleaseResult]:
        return [await ctx.delegate(worker, index) for index in range(3)]

    runtime = runtime_of([worker, boss], [counting("never.ok", calls, Verdict.FAIL)], audit=audit)
    async with runtime.run("run-1") as ctx:
        results = await boss(ctx)
    assert [r.decision for r in results] == [ReleaseDecision.BLOCK] * 3
    assert calls == ["never.ok"] * 3
    decided = audit.of(AuditEventType.RELEASE_DECIDED, "run-1")
    assert [e.decision for e in decided] == ["block"] * 3


async def test_a_result_nested_too_deep_to_check_is_refused() -> None:
    @agent(requires=["safe.ok"])
    async def burying_parent(ctx: Context) -> Any:
        value: Any = await unchecked_child(ctx)
        for _ in range(MAX_RESULT_DEPTH + 1):
            value = [value]
        return value

    runtime = runtime_of([unchecked_child, burying_parent], [counting("safe.ok", [])])
    async with runtime.run("run-1") as ctx:
        with pytest.raises(SdkError, match="agent result"):
            await burying_parent(ctx)


async def test_a_result_that_contains_itself_is_checked_without_looping() -> None:
    calls: list[str] = []

    @agent(requires=["safe.ok"])
    async def looping_parent(ctx: Context) -> Any:
        value: list[Any] = [await unchecked_child(ctx)]
        value.append(value)
        return value

    runtime = runtime_of(
        [unchecked_child, looping_parent], [counting("safe.ok", calls, Verdict.FAIL)]
    )
    async with runtime.run("run-1") as ctx:
        result = await looping_parent(ctx)
    assert result[0].decision is ReleaseDecision.BLOCK


@agent(requires=["safe.grounded"])
async def grounded_child(ctx: Context) -> ReleaseResult:
    return await ctx.release({"t": 1}, evidence=[{"doc": "x"}])


async def released_after_child(calls: list[int], evidence: list[Any]) -> ReleaseResult:
    @agent(requires=["safe.grounded"])
    async def parent(ctx: Context) -> ReleaseResult:
        await grounded_child(ctx)
        return await ctx.release({"t": 1}, evidence=evidence)

    runtime = runtime_of([grounded_child, parent], [grounded(calls)])
    async with runtime.run("run-1") as ctx:
        return await parent(ctx)


async def test_a_receipt_earned_with_evidence_does_not_cover_a_release_without_it() -> None:
    calls: list[int] = []
    result = await released_after_child(calls, [])
    assert result.decision is ReleaseDecision.ABSTAIN
    assert result.reason == "unknown:safe.grounded"
    assert calls == [1]


async def test_a_receipt_is_reused_when_the_parent_gives_the_same_evidence() -> None:
    calls: list[int] = []
    result = await released_after_child(calls, [{"doc": "x"}])
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == [1]


async def test_different_evidence_runs_the_check_again() -> None:
    calls: list[int] = []
    result = await released_after_child(calls, [{"doc": "y"}, {"doc": "z"}])
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == [1, 2]


async def test_a_forwarded_release_that_needed_evidence_is_not_released_without_it() -> None:
    calls: list[int] = []

    @agent(requires=["safe.grounded"])
    async def parent(ctx: Context) -> ReleaseResult:
        return await grounded_child(ctx)

    runtime = runtime_of([grounded_child, parent], [grounded(calls)])
    async with runtime.run("run-1") as ctx:
        result = await parent(ctx)
    assert result.decision is ReleaseDecision.ABSTAIN
    assert calls == [1]


@agent(requires=["x.ok"])
async def numbered_child(ctx: Context, index: int, held: list[Context]) -> ReleaseResult:
    held[:] = [ctx]
    return await ctx.release({"index": index})


async def adoption_seconds(children: int) -> tuple[float, ReleaseDecision]:
    measured: dict[str, Any] = {}

    @agent(requires=["x.ok"])
    async def parent(ctx: Context) -> ReleaseResult:
        held: list[Context] = []
        for index in range(children):
            await numbered_child(ctx, index, held)
        started = time.perf_counter()
        for _ in range(300):
            adopt_receipts(ctx, held[0])
        measured["seconds"] = time.perf_counter() - started
        return await ctx.release({"index": 0})

    calls: list[str] = []
    runtime = runtime_of([numbered_child, parent], [counting("x.ok", calls)], clock=wall_clock)
    async with runtime.run("run-1") as ctx:
        result = await parent(ctx)
    assert len(calls) == children
    return measured["seconds"], result.decision


async def test_the_oldest_child_receipt_is_reused_and_taking_receipts_stays_cheap() -> None:
    few_seconds, few_decision = await adoption_seconds(8)
    many_seconds, many_decision = await adoption_seconds(4000)
    assert few_decision is ReleaseDecision.RELEASE
    assert many_decision is ReleaseDecision.RELEASE
    assert many_seconds < few_seconds * 25 + 0.02


def receipt_about(subject: str, tag: str) -> Receipt:
    at = datetime(2026, 1, 1, tzinfo=UTC)
    return Receipt(
        subject,
        "context",
        "v",
        "1",
        "x.ok",
        Verdict.PASS,
        "issuer",
        "p1",
        at,
        at + timedelta(minutes=5),
        tag,
    )


def test_a_shelf_finds_receipts_by_subject() -> None:
    shelf = ReceiptShelf()
    shelf.add(receipt_about("s1", "t1"))
    shelf.add(receipt_about("s2", "t2"))
    shelf.add(receipt_about("s1", "t1"))
    shelf.add(receipt_about("s1", "t1b"))
    assert [r.tag for r in shelf.about("s1")] == ["t1", "t1b"]
    assert shelf.about("s9") == []
    shelf.discard(receipt_about("s1", "t1"))
    shelf.discard(receipt_about("s9", "t9"))
    assert [r.tag for r in shelf.about("s1")] == ["t1b"]
    assert [r.tag for r in shelf.about("s2")] == ["t2"]
    shelf.discard(receipt_about("s1", "t1b"))
    assert shelf.about("s1") == []


def test_recent_values_forget_the_least_recently_added_first() -> None:
    recent = Recent()
    recent.add("first")
    recent.add("second")
    recent.add("first")
    for number in range(RECENT_LIMIT - 1):
        recent.add(f"filler-{number}")
    assert "first" in recent
    assert "second" not in recent
    assert "filler-0" in recent


def test_recent_values_by_identity_do_not_match_an_equal_copy() -> None:
    recent = Recent(key=id)
    held = ["withheld"]
    recent.add(held)
    assert held in recent
    assert ["withheld"] not in recent
