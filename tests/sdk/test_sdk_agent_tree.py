from collections import Counter
from typing import Any

from multi_agent_support import Recorded, counting, echo
from tystio.agent.devtools.trace import TracedOperation, build_trace
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk import (
    Context,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    agent,
    block,
    register,
)

FAN = 4
looked_up: list[str] = []


@register("search", "lookup", key="query", key_scope="run")
async def lookup(query: str) -> dict[str, str]:
    looked_up.append(query)
    return {"found": query}


@block
async def research(ctx: Context, query: str) -> dict[str, str]:
    await ctx.model("m", {"query": query})
    found = await ctx.tool(lookup, query)
    return {"query": found["found"]}


@agent(requires=["tree.ok"])
async def leaf(ctx: Context, query: str) -> ReleaseResult:
    answer = await research(ctx, query)
    return await ctx.release(answer)


@agent(requires=["tree.ok"])
async def middle(ctx: Context, name: str) -> ReleaseResult:
    results = await ctx.parallel(*(lambda i=i: leaf(ctx, f"{name}.{i}") for i in range(FAN)))
    return await ctx.release({"name": name, "leaves": [r.content.decode() for r in results]})


@agent(requires=["tree.ok"], calls_agents=[middle])
async def root(ctx: Context) -> ReleaseResult:
    results = await ctx.parallel(*(lambda i=i: middle(ctx, f"m{i}") for i in range(FAN)))
    return await ctx.release({"children": len(results)})


def walk(operation: TracedOperation, depth: int = 0) -> list[tuple[int, str, str]]:
    started = [e for e in operation.events if e.event_type is AuditEventType.BLOCK_STARTED]
    if started:
        rows = [(depth, started[0].attributes.get("unit", "block"), started[0].agent_id or "")]
    else:
        rows = [(depth, "operation", operation.events[0].agent_id or "")]
    for child in operation.children:
        rows.extend(walk(child, depth + 1))
    return rows


def units(recorded: Recorded) -> list[AuditEvent]:
    return recorded.of(AuditEventType.BLOCK_STARTED)


async def test_a_three_level_tree_with_fan_four_runs_clean_in_agent_scope() -> None:
    looked_up.clear()
    recorded = Recorded()
    calls: list[str] = []
    runtime = Runtime.development(
        models={"m": echo},
        agents=[leaf, middle, root],
        registered=[lookup],
        verifiers=[counting("tree.ok", calls)],
        audit=recorded,
        policy_scope="agent",
    )
    async with runtime.run("tree") as ctx:
        result = await root(ctx)
        last = ctx.last_release

    assert result.decision is ReleaseDecision.RELEASE
    assert last is result
    assert len(looked_up) == FAN * FAN
    assert recorded.denials() == []
    assert recorded.of(AuditEventType.BLOCK_FAILED) == []
    [completed] = recorded.of(AuditEventType.RUN_COMPLETED)
    assert completed.decision == "release"
    kinds = Counter(e.attributes["unit"] for e in units(recorded) if "unit" in e.attributes)
    assert kinds["agent"] == 1 + FAN + FAN * FAN
    assert len(calls) == 1 + FAN + FAN * FAN


async def test_the_trace_forms_agent_block_and_tool_layers() -> None:
    looked_up.clear()
    recorded = Recorded()
    runtime = Runtime.development(
        models={"m": echo},
        agents=[leaf, middle, root],
        registered=[lookup],
        verifiers=[counting("tree.ok", [])],
        audit=recorded,
        policy_scope="agent",
    )
    async with runtime.run("tree") as ctx:
        await root(ctx)

    trace = build_trace(recorded.events, "tree")
    assert trace.unknown_parents == () and trace.cyclic == ()
    [entry] = trace.roots
    rows = walk(entry)
    assert rows[0] == (0, "agent", "root")
    depths = Counter((depth, kind) for depth, kind, _ in rows)
    assert depths[(1, "agent")] == FAN
    assert depths[(2, "agent")] == FAN * FAN
    assert depths[(3, "block")] == FAN * FAN
    assert depths[(4, "operation")] == 2 * FAN * FAN
    assert all(agent_id == "leaf" for depth, kind, agent_id in rows if depth == 3)

    blocks: list[TracedOperation] = []

    def collect(operation: TracedOperation, depth: int = 0) -> None:
        started = [e for e in operation.events if e.event_type is AuditEventType.BLOCK_STARTED]
        if depth == 3 and started:
            blocks.append(operation)
        for child in operation.children:
            collect(child, depth + 1)

    collect(entry)
    assert len(blocks) == FAN * FAN
    assert all(len(block_.children) == 2 for block_ in blocks)


async def test_the_same_tree_runs_in_union_scope_too() -> None:
    looked_up.clear()
    runtime = Runtime.development(
        models={"m": echo},
        agents=[leaf, middle, root],
        registered=[lookup],
        verifiers=[counting("tree.ok", [])],
    )
    async with runtime.run("tree") as ctx:
        result: Any = await root(ctx)
    assert result.decision is ReleaseDecision.RELEASE
