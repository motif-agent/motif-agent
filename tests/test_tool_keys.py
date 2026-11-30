import asyncio
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from motif.agent.core.effects import EffectJournal, IllegalTransition, InMemoryJournal
from motif.agent.ext.persistence import FileEffectJournal
from motif.agent.sdk import (
    Context,
    EffectIdConflict,
    EffectKeyRequired,
    PolicyLayer,
    RunCapacityExceeded,
    RunIdActive,
    Runtime,
    SdkError,
    SecurityConfig,
    SecurityConfigurationError,
    register,
)
from motif.agent.sdk.development import DEVELOPMENT_LAYER, declared_registry
from motif.agent.sdk.limits import DEFAULT_LIMITS, RuntimeLimits
from motif.agent.sdk.tool_keys import key_digest

charged: list[str] = []


@register("pay", "global_charge", key="order", key_scope="global")
async def global_charge(order: str) -> dict[str, str]:
    charged.append(order)
    return {"order": order}


@register("pay", "readable", key="order", key_scope="global", key_plain=True)
async def readable(order: str) -> dict[str, str]:
    return {"order": order}


@register("pay", "run_charge", key="order", key_scope="run")
async def run_charge(order: str) -> dict[str, str]:
    charged.append(order)
    return {"order": order}


@register("pay", "computed", key=lambda arguments: f"{arguments['order']}-{arguments['n']}")
async def computed(order: str, n: int = 1) -> dict[str, str]:
    return {"order": order}


@register("pay", "numbered", key="n", key_scope="global")
async def numbered(n: int) -> dict[str, int]:
    return {"n": n}


@register("pay", "unkeyed")
async def unkeyed(order: str) -> dict[str, str]:
    charged.append(order)
    return {"order": order}


@register("pay", "manual", key_scope="explicit")
async def manual(order: str) -> dict[str, str]:
    return {"order": order}


@pytest.fixture(autouse=True)
def reset() -> None:
    charged.clear()


def runtime(
    journal: EffectJournal | None = None,
    registered: Sequence[Any] = (),
    limits: RuntimeLimits | None = None,
) -> Runtime:
    security = SecurityConfig.development()
    if journal is not None and not isinstance(journal, InMemoryJournal):
        security = replace(security, allow_volatile_effect_journal=False)
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=security,
        adapters={},
        journal=journal if journal is not None else InMemoryJournal(),
        registered=registered
        or [global_charge, readable, run_charge, computed, numbered, unkeyed, manual],
        limits=limits or DEFAULT_LIMITS,
    )


async def test_global_scope_ignores_the_run() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(global_charge, order="A-1")
    async with rt.run("r2") as ctx:
        with pytest.raises(EffectIdConflict, match="distinguishing value"):
            await ctx.tool(global_charge, "A-1")
        await ctx.tool(global_charge, "A-2")
    assert charged == ["A-1", "A-2"]
    assert rt.effects.journal.state_of(f"pay.global_charge:{key_digest('A-1')}") is not None


async def test_run_scope_prefixes_the_run_id() -> None:
    rt = runtime()
    async with rt.run("r1") as first:
        await first.tool(run_charge, "A-1")
        run_id = first.run_id
        with pytest.raises(EffectIdConflict):
            await first.tool(run_charge, "A-1")
    async with rt.run("r2") as second:
        await second.tool(run_charge, "A-1")
    assert rt.effects.journal.state_of(f"{run_id}:pay.run_charge:{key_digest('A-1')}") is not None
    assert charged == ["A-1", "A-1"]


async def test_callable_keys_and_int_keys_are_stringified() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(computed, "A")
        await ctx.tool(numbered, 7)
        assert (
            rt.effects.journal.state_of(f"{ctx.run_id}:pay.computed:{key_digest('A-1')}")
            is not None
        )
        assert rt.effects.journal.state_of(f"pay.numbered:{key_digest('7')}") is not None


async def test_empty_and_wrongly_typed_key_values_are_refused() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        with pytest.raises(SdkError, match="must not be empty"):
            await ctx.tool(global_charge, "")
        with pytest.raises(SdkError, match="must be str or int"):
            await ctx.tool(numbered, True)


async def test_an_explicit_effect_id_overrides_the_scope_rules() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(global_charge, "A-1", effect_id="custom-1")
    assert rt.effects.journal.state_of("custom-1") is not None


async def test_explicit_scope_requires_an_effect_id() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        with pytest.raises(SdkError, match="needs effect_id"):
            await ctx.tool(manual, "A-1")
        assert await ctx.tool(manual, "A-1", effect_id="m1") == {"order": "A-1"}


async def test_unkeyed_tools_get_sequential_ids_on_a_volatile_journal() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(unkeyed, "A")
        await ctx.tool(unkeyed, "A")
        assert rt.effects.journal.state_of(f"{ctx.run_id}:pay.unkeyed:1") is not None
        assert rt.effects.journal.state_of(f"{ctx.run_id}:pay.unkeyed:2") is not None


async def test_the_classic_call_form_still_works() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        assert await global_charge(ctx, "e1", order="A-1") == {"order": "A-1"}
        with pytest.raises(IllegalTransition):
            await global_charge(ctx, "e1", order="A-1")


async def test_a_conflict_is_still_an_illegal_transition_and_an_sdk_error() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(global_charge, "A-1")
        with pytest.raises(EffectIdConflict) as caught:
            await ctx.tool(global_charge, "A-1")
    assert isinstance(caught.value, IllegalTransition)
    assert isinstance(caught.value, SdkError)


def test_a_key_must_name_a_parameter() -> None:
    with pytest.raises(SdkError, match="key 'missing' is not a parameter"):

        @register("pay", "bad", key="missing")
        async def bad(order: str) -> None: ...


@pytest.mark.parametrize(
    ("key", "scope"),
    [("order", "weird"), (None, "global"), (None, "run"), ("order", "explicit"), (3, None)],
)
def test_invalid_key_and_scope_combinations_are_refused(key: Any, scope: Any) -> None:
    with pytest.raises(SdkError, match="sdk/decorators.py: register"):

        @register("pay", "bad", key=key, key_scope=scope)
        async def bad(order: str) -> None: ...


def test_key_options_do_not_apply_to_nodes() -> None:
    from motif.agent.sdk import block

    with pytest.raises(SdkError, match="key and key_scope"):

        @register("pay", "node", key="x")
        @block
        async def node(ctx: Context) -> None: ...


def test_a_durable_journal_refuses_unkeyed_tools(tmp_path: Path) -> None:
    journal = FileEffectJournal(tmp_path / "j.log")
    try:
        with pytest.raises(EffectKeyRequired, match="pay.unkeyed") as caught:
            runtime(journal)
        assert isinstance(caught.value, SecurityConfigurationError)
        runtime(journal, registered=[global_charge, run_charge, manual])
    finally:
        journal.close()


async def test_a_durable_journal_rejects_a_repeat_order_across_a_restart(tmp_path: Path) -> None:
    registered = [global_charge, run_charge, manual]
    first = FileEffectJournal(tmp_path / "j.log")
    async with runtime(first, registered).run("r1") as ctx:
        await ctx.tool(global_charge, "A-1")
        await ctx.tool(run_charge, "A-1")
    first.close()
    second = FileEffectJournal(tmp_path / "j.log")
    try:
        rt = runtime(second, registered)
        async with rt.run("r2") as ctx:
            with pytest.raises(EffectIdConflict):
                await ctx.tool(global_charge, "A-1")
            await ctx.tool(run_charge, "A-1")
    finally:
        second.close()
    assert charged == ["A-1", "A-1", "A-1"]


async def test_a_durable_journal_refuses_auto_ids_at_call_time() -> None:
    rt = runtime()
    object.__setattr__(rt._security, "journal", object())
    async with rt.run("r1") as ctx:
        with pytest.raises(EffectKeyRequired):
            await ctx.tool(unkeyed, "A")


async def test_the_same_run_id_twice_raises_run_id_active() -> None:
    rt = runtime()
    started = asyncio.Event()
    release = asyncio.Event()

    async def hold() -> None:
        async with rt.run("same"):
            started.set()
            await release.wait()

    task = asyncio.create_task(hold())
    await started.wait()
    with pytest.raises(RunIdActive, match="sdk/runtime.py: run: run_id_active"):
        async with rt.run("same"):
            pass
    release.set()
    await task


async def test_too_many_open_runs_raises_run_capacity_exceeded() -> None:
    rt = runtime(limits=RuntimeLimits(max_open_runs=1))
    async with rt.run("one"):
        with pytest.raises(RunCapacityExceeded, match="run_capacity_exceeded"):
            async with rt.run("two"):
                pass


async def test_generated_effect_ids_do_not_contain_the_key_text() -> None:
    rt = runtime()
    secret = "Do you sell gift cards?"
    async with rt.run("r1") as ctx:
        await ctx.tool(global_charge, secret)
        assert rt.effects.journal.state_of(f"pay.global_charge:{secret}") is None
        assert rt.effects.journal.state_of(f"pay.global_charge:{key_digest(secret)}") is not None
    assert secret not in key_digest(secret)


async def test_key_plain_keeps_the_readable_key_in_the_effect_id() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(readable, "A-1")
        assert rt.effects.journal.state_of("pay.readable:A-1") is not None


def test_key_plain_needs_a_key() -> None:
    with pytest.raises(SdkError, match="key_plain needs a key"):
        register("pay", "x", key_plain=True)
