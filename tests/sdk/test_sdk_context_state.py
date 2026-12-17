from collections.abc import Callable
from typing import Any

import pytest

from motif.agent.sdk import Context, Runtime, agent
from motif.agent.sdk.execution.frame import STATE_LIFETIMES, Frame, frame_of

DERIVATIONS: dict[str, Callable[[Frame], Frame]] = {
    "scoped": lambda frame: frame.scoped("op-1", node_id="node-1"),
    "for_agent": lambda frame: frame.for_agent("agent-1", node_id="node-1"),
    "enter_invocation": lambda frame: frame.enter_invocation(),
    "within": lambda frame: frame.within(frozenset()),
    "collecting": lambda frame: frame.collecting({}),
    "sharing_call_scopes": lambda frame: frame.sharing_call_scopes(frame.within(frozenset())),
    "outside_call_scopes": lambda frame: frame.outside_call_scopes(),
    "at_node": lambda frame: frame.at_node("node-1"),
}


def fields(frame: Frame) -> dict[str, Any]:
    return dict(vars(frame))


async def test_a_context_holds_only_its_frame_and_every_frame_field_declares_its_lifetime() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        assert vars(ctx) == {"_frame": frame_of(ctx)}
        assert set(fields(frame_of(ctx))) == set(STATE_LIFETIMES)
        assert set(STATE_LIFETIMES.values()) == {"run", "invocation", "scope"}


@pytest.mark.parametrize("name", DERIVATIONS)
async def test_a_derived_frame_shares_run_state_and_keeps_the_parent_unchanged(
    name: str,
) -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        frame = frame_of(ctx)
        before = fields(frame)
        child = DERIVATIONS[name](frame)
        assert fields(frame) == before
        assert all(fields(frame)[f] is before[f] for f in before)
        assert set(fields(child)) == set(STATE_LIFETIMES)
        for field, lifetime in STATE_LIFETIMES.items():
            if lifetime == "run":
                assert fields(child)[field] is fields(frame)[field], field


async def test_a_scoped_context_is_a_new_context_and_leaves_its_parent_unchanged() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        frame = frame_of(ctx)
        child = ctx.scoped("op-1", node_id="node-1")
        assert type(child) is type(ctx) and child is not ctx
        assert frame_of(ctx) is frame
        assert (ctx.scope_operation_id, ctx.node_id) == (None, None)
        assert (child.scope_operation_id, child.node_id) == ("op-1", "node-1")
        assert frame_of(child).run is frame.run


async def test_entering_an_invocation_gives_fresh_invocation_state() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        frame = frame_of(ctx)
        child = frame.enter_invocation()
        assert child.invocation is not frame.invocation
        assert child.receipts == frame.receipts
        assert child.receipts is not frame.receipts


@pytest.mark.parametrize("name", [n for n in DERIVATIONS if n != "enter_invocation"])
async def test_other_derivations_share_the_invocation_state(name: str) -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        frame = frame_of(ctx)
        child = DERIVATIONS[name](frame)
        assert child.invocation is frame.invocation
        assert child.receipts is frame.receipts


seen: list[Context] = []


@agent
async def remembers(ctx: Context) -> str:
    seen.append(ctx)
    return "done"


async def test_an_agent_sees_the_run_state_of_its_caller() -> None:
    seen.clear()
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        await remembers(ctx)
        (inner,) = seen
        assert inner is not ctx
        for field, lifetime in STATE_LIFETIMES.items():
            if lifetime == "run":
                assert fields(frame_of(inner))[field] is fields(frame_of(ctx))[field], field
