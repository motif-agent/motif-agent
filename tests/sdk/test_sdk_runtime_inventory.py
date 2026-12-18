from dataclasses import replace

import pytest

from motif.agent.core.effects.journal import journal_traits
from motif.agent.core.mediation.kernel import Operation
from motif.agent.sdk import (
    OperationKind,
    PolicyLayer,
    Runtime,
    RuntimeClosed,
    RuntimeInventory,
    SdkError,
    SecurityConfig,
)
from motif.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry

ROUTE = (OperationKind.TOOL_CALL, "crm", "update")


async def live(content: bytes, operation: Operation) -> bytes:
    return b'"live"'


async def recorded(content: bytes, operation: Operation) -> bytes:
    return b'"recorded"'


def local_runtime() -> Runtime:
    security = SecurityConfig.development()
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=replace(security, allow_volatile_effect_journal=True),
        adapters={ROUTE: live},
    )


def test_the_inventory_reports_what_the_runtime_was_built_with() -> None:
    runtime = local_runtime()
    inventory = runtime.inventory()
    assert isinstance(inventory, RuntimeInventory)
    assert inventory.routes == frozenset({ROUTE})
    assert inventory.components.adapters == {ROUTE: live}
    assert not journal_traits(inventory.journal).durable
    assert inventory.analysis.registered_routes == frozenset({ROUTE})
    assert inventory.release_basis == runtime.inventory().release_basis


async def test_a_replay_serves_every_route_from_the_recorded_adapter() -> None:
    runtime = local_runtime()
    runtime.replay_through(recorded, "replay")
    async with runtime.run("r") as ctx:
        outcome = await ctx.call("crm", "update", {"id": 1}, effect_id="e1")
    assert outcome.result == b'"recorded"'


async def test_a_replay_is_refused_while_a_run_is_open() -> None:
    runtime = local_runtime()
    async with runtime.run("r"):
        with pytest.raises(SdkError, match=r"^sdk/execution/runtime.py: replay: refused; 1 run"):
            runtime.replay_through(recorded, "replay")


async def test_a_replay_is_refused_once_the_runtime_is_closed() -> None:
    runtime = local_runtime()
    await runtime.aclose()
    with pytest.raises(RuntimeClosed, match=r"^sdk/execution/runtime.py: replay: the runtime is"):
        runtime.replay_through(recorded, "replay")
