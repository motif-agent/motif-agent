import inspect
from collections.abc import Awaitable, Callable
from typing import Any, cast

import pytest

from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.effects.errors import DefinitelyNotExecuted
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.sdk import (
    Context,
    EffectIdConflict,
    PolicyLayer,
    Runtime,
    SdkError,
    SecurityConfig,
    register,
)
from tystio.agent.sdk.agents.registered import Registered
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.limits import DEFAULT_LIMITS
from tystio.agent.sdk.execution.runtime import services_of

failures_left: list[int] = []


@register("pay", "charge", key="order", key_scope="global")
async def charge(order: str, amount: str = "1", note: str | None = None) -> dict[str, str]:
    if failures_left:
        failures_left.pop()
        raise DefinitelyNotExecuted("provider is down")
    return {"order": order}


untyped_charge = cast(Any, charge)

ToolPath = Callable[[Context], Awaitable[Any]]

TOOL_PATHS: dict[str, ToolPath] = {
    "direct": lambda ctx: charge(ctx, order="A"),
    "direct_positional": lambda ctx: charge(ctx, "A"),
    "ctx.tool": lambda ctx: ctx.tool(charge, order="A"),
    "ctx.tool_positional": lambda ctx: ctx.tool(charge, "A"),
    "ctx.call": lambda ctx: ctx.call("pay", "charge", {"order": "A"}),
    "ctx.call_with_defaults": lambda ctx: ctx.call(
        "pay", "charge", {"order": "A", "amount": "1", "note": None}
    ),
}

CONTEXT_TOOL_METHODS = frozenset({"call", "retry", "tool"})
CONTEXT_OTHER_METHODS = frozenset(
    {"annotate", "declassify", "delegate", "invoke", "label", "model", "parallel", "read"}
    | {"read_signed", "release", "verify", "effect_ids", "scoped"}
)
REGISTERED_TOOL_METHODS = frozenset({"dispatch", "arguments", "adapter"})


def runtime() -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=InMemoryJournal(),
        registered=[charge],
        limits=DEFAULT_LIMITS,
    )


@pytest.fixture(autouse=True)
def reset() -> None:
    failures_left.clear()


async def recorded(path: ToolPath) -> tuple[str, str]:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await path(ctx)
        (effect_id,) = ctx.effects_reached
    return effect_id, services_of(rt).journal.meta_of(effect_id).payload_digest


async def test_every_tool_path_records_the_same_effect_and_value() -> None:
    results = {name: await recorded(path) for name, path in TOOL_PATHS.items()}
    assert len(set(results.values())) == 1, results


async def test_a_retry_records_the_value_the_first_call_did() -> None:
    failures_left.append(1)
    rt = runtime()
    async with rt.run("r1") as ctx:
        with pytest.raises(SdkError) as raised:
            await charge(ctx, order="A")
        effect_id = getattr(raised.value, "effect_id", None)
        assert isinstance(effect_id, str)
        outcome = await ctx.retry("pay", "charge", {"order": "A"}, effect_id=effect_id)
    assert outcome.state is EffectState.CONFIRMED


async def test_a_retry_with_other_arguments_names_the_changed_intent() -> None:
    failures_left.append(1)
    rt = runtime()
    async with rt.run("r1") as ctx:
        with pytest.raises(SdkError) as raised:
            await charge(ctx, order="A")
        effect_id = getattr(raised.value, "effect_id", None)
        assert isinstance(effect_id, str)
        with pytest.raises(EffectIdConflict, match="differs from the recorded intent"):
            await ctx.retry("pay", "charge", {"order": "A", "amount": "2"}, effect_id=effect_id)


@pytest.mark.parametrize(
    "call",
    [
        lambda ctx: untyped_charge(ctx, "A", "1", None, "extra"),
        lambda ctx: untyped_charge(ctx, order="A", extra=1),
        lambda ctx: ctx.call("pay", "charge", {"order": "A", "extra": 1}),
        lambda ctx: ctx.call("pay", "charge", {}),
        lambda ctx: ctx.call("pay", "charge", ["A"]),
    ],
)
async def test_arguments_that_do_not_match_the_tool_are_refused_by_name(
    call: Callable[[Context], Awaitable[Any]],
) -> None:
    async with runtime().run("r1") as ctx:
        with pytest.raises(SdkError, match=r"^sdk/[a-z/_]+\.py: [a-z]+: pay\.charge"):
            await call(ctx)


def public_methods(cls: type) -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(cls)
        if not name.startswith("_") and callable(member) and not isinstance(member, type)
    }


def test_every_context_method_is_classified_as_a_tool_path_or_not() -> None:
    assert public_methods(Context) == CONTEXT_TOOL_METHODS | CONTEXT_OTHER_METHODS


def test_every_registered_tool_method_is_covered_by_the_path_table() -> None:
    assert public_methods(Registered) == REGISTERED_TOOL_METHODS
