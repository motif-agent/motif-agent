import asyncio
from collections.abc import Sequence
from typing import Any

import pytest

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk import (
    MODEL_ACTION,
    Context,
    OperationKind,
    ReleaseResult,
    Runtime,
    Snapshot,
    Verdict,
    VerificationResult,
    agent,
    verifier,
)


class Recorded:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)

    def of(self, event_type: AuditEventType) -> list[AuditEvent]:
        return [e for e in self.events if e.event_type is event_type]

    def started(self) -> dict[str, AuditEvent]:
        return {
            (e.node_id or "").rsplit(".", 1)[-1]: e for e in self.of(AuditEventType.BLOCK_STARTED)
        }


async def echo(request: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True}


async def test_agent_calls_form_a_tree_of_operations() -> None:
    audit = Recorded()

    @agent
    async def leaf(ctx: Context) -> ReleaseResult:
        await ctx.invoke(OperationKind.MODEL_CALL, "m", MODEL_ACTION, {"q": 1})
        return await ctx.release({"leaf": True})

    @agent
    async def entry(ctx: Context) -> ReleaseResult:
        await leaf(ctx)
        return await ctx.release({"entry": True})

    runtime = Runtime.development(models={"m": echo}, agents=[leaf, entry], audit=audit)
    async with runtime.run("run-1") as ctx:
        await entry(ctx)

    started = audit.started()
    assert started["entry"].parent_operation_id is None
    assert started["leaf"].parent_operation_id == started["entry"].operation_id
    [call] = audit.of(AuditEventType.OPERATION_AUTHORIZED)
    assert call.parent_operation_id == started["leaf"].operation_id
    released = audit.of(AuditEventType.RELEASE_DECIDED)
    assert [e.parent_operation_id for e in released] == [
        started["leaf"].operation_id,
        started["entry"].operation_id,
    ]
    assert {e.attributes["unit"] for e in audit.of(AuditEventType.BLOCK_STARTED)} == {"agent"}
    assert len(audit.of(AuditEventType.BLOCK_COMPLETED)) == 2


async def test_a_failing_agent_records_why_it_failed() -> None:
    audit = Recorded()

    @agent
    async def broken(ctx: Context) -> None:
        raise ValueError("boom")

    runtime = Runtime.development(agents=[broken], audit=audit)
    with pytest.raises(ValueError, match="boom"):
        async with runtime.run("run-1") as ctx:
            await broken(ctx)

    [failed] = audit.of(AuditEventType.BLOCK_FAILED)
    assert failed.reason_code == "ValueError"
    assert failed.attributes["unit"] == "agent"
    assert audit.of(AuditEventType.BLOCK_COMPLETED) == []


async def test_in_agent_scope_a_child_release_is_not_the_parents_last_release() -> None:
    seen: dict[str, ReleaseResult | None] = {}

    @agent
    async def child(ctx: Context) -> ReleaseResult:
        result = await ctx.release({"child": 1})
        seen["child"] = ctx.last_release
        return result

    @agent
    async def parent(ctx: Context) -> ReleaseResult:
        await child(ctx)
        seen["parent_before"] = ctx.last_release
        result = await ctx.release({"parent": 1})
        seen["parent_after"] = ctx.last_release
        return result

    runtime = Runtime.development(agents=[child, parent], policy_scope="agent")
    async with runtime.run("run-1") as ctx:
        result = await parent(ctx)
        seen["run"] = ctx.last_release

    child_release = seen["child"]
    assert child_release is not None and child_release.content == b'{"child":1}'
    assert seen["parent_before"] is None
    assert seen["parent_after"] is result
    assert seen["run"] is result


async def test_in_union_scope_a_child_release_stays_the_runs_last_release() -> None:
    seen: dict[str, ReleaseResult | None] = {}

    @agent
    async def child(ctx: Context) -> ReleaseResult:
        return await ctx.release({"child": 1})

    @agent
    async def parent(ctx: Context) -> ReleaseResult:
        result = await child(ctx)
        seen["after_child"] = ctx.last_release
        seen["child"] = result
        return result

    runtime = Runtime.development(agents=[child, parent], policy_scope="union")
    async with runtime.run("run-1") as ctx:
        await parent(ctx)

    assert seen["after_child"] is seen["child"]


async def test_the_run_decision_comes_from_the_entry_agent_not_from_a_child() -> None:
    audit = Recorded()

    def reject(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        return VerificationResult(Verdict.FAIL)

    checked = verifier("child.ok", verifier_id="child-ok")(reject)

    @agent(requires=["child.ok"])
    async def child(ctx: Context) -> ReleaseResult:
        return await ctx.release({"child": 1})

    @agent
    async def releasing_parent(ctx: Context) -> ReleaseResult:
        await child(ctx)
        return await ctx.release({"parent": 1})

    @agent
    async def silent_parent(ctx: Context) -> None:
        await child(ctx)

    runtime = Runtime.development(
        agents=[child, releasing_parent, silent_parent],
        verifiers=[checked],
        audit=audit,
        policy_scope="agent",
    )
    async with runtime.run("run-1") as ctx:
        await releasing_parent(ctx)
    async with runtime.run("run-2") as ctx:
        await silent_parent(ctx)

    decisions = {e.run_id: e.decision for e in audit.of(AuditEventType.RUN_COMPLETED)}
    assert decisions == {"run-1": "release", "run-2": "completed"}


async def test_concurrent_invocations_of_one_agent_keep_their_own_last_release() -> None:
    @agent
    async def worker(ctx: Context, index: int) -> bool:
        await ctx.release({"index": index})
        await asyncio.sleep(0)
        last = ctx.last_release
        return last is not None and last.content == f'{{"index":{index}}}'.encode()

    @agent
    async def fan_out(ctx: Context) -> list[bool]:
        return list(await asyncio.gather(*[worker(ctx, i) for i in range(20)]))

    runtime = Runtime.development(agents=[worker, fan_out], policy_scope="agent")
    async with runtime.run("run-1") as ctx:
        assert await fan_out(ctx) == [True] * 20


async def test_effect_id_sequences_are_shared_by_the_agents_of_one_run() -> None:
    issued: dict[str, list[str]] = {"run-1": [], "run-2": []}

    @agent
    async def first(ctx: Context) -> None:
        issued[ctx.run_id].append(next(ctx.effect_ids("add")))

    @agent
    async def second(ctx: Context) -> None:
        issued[ctx.run_id].append(next(ctx.effect_ids("add")))

    runtime = Runtime.development(agents=[first, second])
    async with runtime.run("run-1") as ctx:
        await first(ctx)
        await second(ctx)
    async with runtime.run("run-2") as ctx:
        await second(ctx)

    assert issued == {
        "run-1": ["c:=run-1:add:1", "c:=run-1:add:2"],
        "run-2": ["c:=run-2:add:1"],
    }


async def test_a_delegated_run_starts_its_own_effect_id_sequence() -> None:
    issued: list[str] = []

    @agent
    async def child(ctx: Context) -> str:
        issued.append(next(ctx.effect_ids("add")))
        return ctx.run_id

    @agent(delegates_to=[child])
    async def parent(ctx: Context) -> str:
        issued.append(next(ctx.effect_ids("add")))
        child_run: str = await ctx.delegate(child)
        issued.append(next(ctx.effect_ids("add")))
        return child_run

    runtime = Runtime.development(agents=[child, parent])
    async with runtime.run("run-1") as ctx:
        child_run = await parent(ctx)
    assert child_run == "run-1~child.1"
    assert issued == ["c:=run-1:add:1", "c:=run-1~child.1:add:1", "c:=run-1:add:2"]
