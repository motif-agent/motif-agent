from collections.abc import Callable
from typing import Any

import pytest

from motif.agent.sdk import Context, Runtime, agent
from motif.agent.sdk.execution.context import _STATE_LIFETIMES

DERIVATIONS: dict[str, Callable[[Context], Context]] = {
    "scoped": lambda ctx: ctx.scoped("op-1", node_id="node-1"),
    "_for_agent": lambda ctx: ctx._for_agent("agent-1", node_id="node-1"),
    "_enter_invocation": lambda ctx: ctx._enter_invocation(),
    "_within": lambda ctx: ctx._within(frozenset()),
    "_outside_call_scopes": lambda ctx: ctx._outside_call_scopes(),
    "_at_node": lambda ctx: ctx._at_node("node-1"),
}


def fields(ctx: Context) -> dict[str, Any]:
    return vars(ctx)


async def test_every_context_field_declares_its_lifetime() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        assert set(fields(ctx)) == set(_STATE_LIFETIMES)
        assert set(_STATE_LIFETIMES.values()) == {"run", "invocation", "scope"}


@pytest.mark.parametrize("name", DERIVATIONS)
async def test_a_derived_context_shares_run_state_and_keeps_the_parent_unchanged(
    name: str,
) -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        before = dict(fields(ctx))
        child = DERIVATIONS[name](ctx)
        assert fields(ctx) == before
        assert all(fields(ctx)[f] is before[f] for f in before)
        assert set(fields(child)) == set(_STATE_LIFETIMES)
        for field, lifetime in _STATE_LIFETIMES.items():
            if lifetime == "run":
                assert fields(child)[field] is fields(ctx)[field], field


async def test_entering_an_invocation_gives_fresh_invocation_state() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        child = ctx._enter_invocation()
        assert child._invocation is not ctx._invocation
        assert child._receipts == ctx._receipts
        assert child._receipts is not ctx._receipts


@pytest.mark.parametrize("name", [n for n in DERIVATIONS if n != "_enter_invocation"])
async def test_other_derivations_share_the_invocation_state(name: str) -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        child = DERIVATIONS[name](ctx)
        assert child._invocation is ctx._invocation
        assert child._receipts is ctx._receipts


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
        for field, lifetime in _STATE_LIFETIMES.items():
            if lifetime == "run":
                assert fields(inner)[field] is fields(ctx)[field], field
