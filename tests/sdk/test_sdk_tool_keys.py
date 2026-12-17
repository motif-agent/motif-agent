import asyncio
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from forking_support import FORKING
from motif.agent.core.effects.errors import IllegalTransition, JournalUnavailable
from motif.agent.core.effects.ids import STABLE_RUN_MARK, EffectIds, call_run_key
from motif.agent.core.effects.journal import EffectJournal, EffectMeta
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.ext.storage.journal import FileEffectJournal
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
from motif.agent.sdk.agents.tool_keys import key_digest
from motif.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.limits import DEFAULT_LIMITS, RuntimeLimits
from motif.agent.sdk.execution.runtime import services_of
from waiting import park, run_ready_tasks

charged: list[str] = []


@register("pay", "global_charge", key="order", key_scope="global")
async def global_charge(order: str) -> dict[str, str]:
    charged.append(order)
    return {"order": order}


@register("pay", "run_charge", key="order", key_scope="run")
async def run_charge(order: str) -> dict[str, str]:
    charged.append(order)
    return {"order": order}


@register(
    "pay",
    "computed",
    key_scope="run",
    key=lambda arguments: f"{arguments['order']}-{arguments['n']}",
)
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
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal if journal is not None else InMemoryJournal(),
        registered=registered or [global_charge, run_charge, computed, numbered, unkeyed, manual],
        limits=limits or DEFAULT_LIMITS,
    )


async def test_global_scope_ignores_the_run() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(global_charge, order="A-1")
    async with rt.run("r2") as ctx:
        with pytest.raises(EffectIdConflict, match="already completed"):
            await ctx.tool(global_charge, "A-1")
        await ctx.tool(global_charge, "A-2")
    assert charged == ["A-1", "A-2"]
    assert (
        services_of(rt).effects.journal.state_of(f"g:pay.global_charge:{key_digest('A-1')}")
        is not None
    )


async def test_run_scope_prefixes_the_run_id() -> None:
    rt = runtime()
    async with rt.run("r1") as first:
        await first.tool(run_charge, "A-1")
        run_id = first.run_id
        with pytest.raises(EffectIdConflict):
            await first.tool(run_charge, "A-1")
    async with rt.run("r2") as second:
        await second.tool(run_charge, "A-1")
    assert (
        services_of(rt).effects.journal.state_of(f"r:{run_id}:pay.run_charge:{key_digest('A-1')}")
        is not None
    )
    assert charged == ["A-1", "A-1"]


async def test_callable_keys_and_int_keys_are_stringified() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(computed, "A")
        await ctx.tool(numbered, 7)
        assert (
            services_of(rt).effects.journal.state_of(
                f"r:{ctx.run_id}:pay.computed:{key_digest('A-1')}"
            )
            is not None
        )
        assert (
            services_of(rt).effects.journal.state_of(f"g:pay.numbered:{key_digest(7)}") is not None
        )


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
    assert services_of(rt).effects.journal.state_of("custom-1") is not None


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
        prefix = f"c:{frame_of(ctx).run.identity.key}:pay.unkeyed"
        assert services_of(rt).effects.journal.state_of(f"{prefix}:1") is not None
        assert services_of(rt).effects.journal.state_of(f"{prefix}:2") is not None


async def test_a_direct_call_uses_the_declared_key() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        assert await global_charge(ctx, order="A-1") == {"order": "A-1"}
        with pytest.raises(EffectIdConflict):
            await ctx.tool(global_charge, order="A-1")
        assert await global_charge.dispatch(ctx, (), {"order": "A-2"}, effect_id="e2") == {
            "order": "A-2"
        }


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

        @register("pay", "bad", key_scope="run", key="missing")
        async def bad(order: str) -> None: ...


@pytest.mark.parametrize(
    ("key", "scope"),
    [("order", "weird"), (None, "global"), (None, "run"), ("order", "explicit"), (3, None)],
)
def test_invalid_key_and_scope_combinations_are_refused(key: Any, scope: Any) -> None:
    with pytest.raises(SdkError, match="sdk/agents/registered.py: register"):

        @register("pay", "bad", key=key, key_scope=scope)
        async def bad(order: str) -> None: ...


def test_key_options_do_not_apply_to_nodes() -> None:
    from motif.agent.sdk import block

    with pytest.raises(SdkError, match="key and key_scope"):

        @register("pay", "node", key_scope="run", key="x")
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


class DeclaredDurable:
    durable = True


async def test_a_durable_journal_refuses_auto_ids_at_call_time() -> None:
    rt = runtime()
    object.__setattr__(services_of(rt)._security, "journal", DeclaredDurable())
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
    with pytest.raises(RunIdActive, match="sdk/execution/runs.py: run: run_id_active"):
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
        assert services_of(rt).effects.journal.state_of(f"g:pay.global_charge:{secret}") is None
        assert (
            services_of(rt).effects.journal.state_of(f"g:pay.global_charge:{key_digest(secret)}")
            is not None
        )
    assert secret not in key_digest(secret)


lookups: list[str] = []


@register("docs", "search", key_scope="call")
async def search(query: str) -> dict[str, str]:
    lookups.append(query)
    return {"query": query}


@register("X:pay", "charge", key="order", key_scope="global")
async def colon_global(order: str) -> dict[str, str]:
    charged.append(f"global:{order}")
    return {"order": order}


@register("pay", "charge", key_scope="run", key="order")
async def colon_run(order: str) -> dict[str, str]:
    charged.append(f"run:{order}")
    return {"order": order}


@register("a.b", "c", key="order", key_scope="global")
async def dotted_resource(order: str) -> dict[str, str]:
    return {"order": order}


@register("a", "b.c", key="order", key_scope="global")
async def dotted_action(order: str) -> dict[str, str]:
    return {"order": order}


@register("pay", "any_number", key="n", key_scope="global")
async def any_number(n: Any) -> dict[str, Any]:
    return {"n": n}


@register("pay", "broken_key", key_scope="run", key=lambda arguments: arguments["missing"])
async def broken_key(order: str) -> dict[str, str]:
    return {"order": order}


@register("pay", "slow", key="order", key_scope="global")
async def slow(order: str) -> dict[str, str]:
    charged.append(order)
    await park()
    return {"order": order}


async def test_a_run_scoped_id_cannot_equal_a_global_id_of_a_colon_named_tool() -> None:
    rt = runtime(registered=[colon_global, colon_run])
    async with rt.run("X") as ctx:
        await ctx.tool(colon_run, "K")
        await ctx.tool(colon_global, "K")
    assert charged == ["run:K", "global:K"]
    digest = key_digest("K")
    assert services_of(rt).effects.journal.state_of(f"r:X:pay.charge:{digest}") is not None
    assert services_of(rt).effects.journal.state_of(f"g:X%3Apay.charge:{digest}") is not None


async def test_colons_and_percents_in_a_run_id_are_encoded() -> None:
    rt = runtime()
    async with rt.run("a:b%c") as ctx:
        await ctx.tool(run_charge, "K")
    assert (
        services_of(rt).effects.journal.state_of(f"r:a%3Ab%25c:pay.run_charge:{key_digest('K')}")
        is not None
    )


async def test_dots_inside_a_resource_or_action_keep_routes_apart() -> None:
    rt = runtime(registered=[dotted_resource, dotted_action])
    async with rt.run("r1") as ctx:
        await ctx.tool(dotted_resource, "K")
        await ctx.tool(dotted_action, "K")


@pytest.mark.parametrize("prefix", ["g:", "r:", "c:"])
async def test_an_explicit_effect_id_may_not_use_a_reserved_prefix(prefix: str) -> None:
    rt = runtime()
    forged = f"{prefix}pay.global_charge:{key_digest('A-1')}"
    async with rt.run("r1") as ctx:
        with pytest.raises(SdkError, match="reserved for generated ids"):
            await ctx.tool(manual, "bob", effect_id=forged)
        with pytest.raises(SdkError, match="reserved for generated ids"):
            await manual.dispatch(ctx, (), {"order": "bob"}, effect_id=forged)
        with pytest.raises(SdkError, match="reserved for generated ids"):
            await ctx.call("pay", "manual", {"order": "bob"}, effect_id=forged)
        await ctx.tool(global_charge, "A-1")
    assert charged == ["A-1"]


async def test_a_run_id_may_not_contain_the_delegation_separator() -> None:
    rt = runtime()
    with pytest.raises(SdkError, match="reserved for delegated runs"):
        async with rt.run("r1~worker.1"):
            pass
    async with rt.run("r1/worker.1"):
        pass


async def test_a_reused_run_id_does_not_collide_on_unkeyed_tools() -> None:
    rt = runtime()
    for _ in range(2):
        async with rt.run("same") as ctx:
            await ctx.tool(unkeyed, "A")
    assert charged == ["A", "A"]


async def test_a_reused_run_id_still_deduplicates_run_scoped_keys() -> None:
    rt = runtime()
    async with rt.run("same") as ctx:
        await ctx.tool(run_charge, "A")
    async with rt.run("same") as ctx:
        with pytest.raises(EffectIdConflict):
            await ctx.tool(run_charge, "A")
    assert charged == ["A"]


async def test_call_scope_runs_every_call_as_a_separate_effect() -> None:
    lookups.clear()
    rt = runtime(registered=[search])
    async with rt.run("r1") as ctx:
        await ctx.tool(search, "q")
        await ctx.tool(search, "q")
        await asyncio.gather(ctx.tool(search, "q"), ctx.tool(search, "q"))
    assert lookups == ["q"] * 4


async def test_call_scope_is_allowed_on_a_durable_journal(tmp_path: Path) -> None:
    lookups.clear()
    for _ in range(2):
        journal = FileEffectJournal(tmp_path / "j.log")
        try:
            async with runtime(journal, [search]).run("r1") as ctx:
                await ctx.tool(search, "q")
                await ctx.tool(search, "q")
        finally:
            journal.close()
    assert lookups == ["q"] * 4


async def test_reopening_a_file_journal_drops_the_calls_of_ended_runs(tmp_path: Path) -> None:
    path = tmp_path / "j.log"
    journal = FileEffectJournal(path)
    try:
        async with runtime(journal, [search]).run("r1") as ctx:
            await ctx.tool(search, "q")
            (called,) = ctx.effects_reached
        stable = next(EffectIds("r1", "resume"))
        meta = EffectMeta((OperationKind.TOOL_CALL, "docs", "resume"), "a" * 64, RecoveryMode.NONE)
        journal.begin(stable, meta)
        for state in (EffectState.AUTHORIZED, EffectState.DISPATCHED, EffectState.CONFIRMED):
            journal.append(stable, state)
    finally:
        journal.close()
    keys = (call_run_key(called), call_run_key(stable))
    assert [key is not None and key.startswith(STABLE_RUN_MARK) for key in keys] == [False, True]
    with FileEffectJournal(path) as reopened:
        assert reopened.compacted_on_open == 1
        assert reopened.state_of(called) is None
        assert reopened.state_of(stable) is EffectState.CONFIRMED
    assert path.read_bytes().count(b"\n") == 1
    assert len(list(tmp_path.glob("j.log.*.archive"))) == 1


def test_call_scope_refuses_a_key() -> None:
    with pytest.raises(SdkError, match="key_scope 'call' contradicts a key"):
        register("docs", "bad", key="query", key_scope="call")


def test_the_unkeyed_message_names_the_call_scope(tmp_path: Path) -> None:
    journal = FileEffectJournal(tmp_path / "j.log")
    try:
        with pytest.raises(EffectKeyRequired, match="key_scope='call'.*no duplicate protection"):
            runtime(journal)
    finally:
        journal.close()


async def test_int_and_str_keys_do_not_collide() -> None:
    rt = runtime(registered=[any_number])
    async with rt.run("r1") as ctx:
        await ctx.tool(any_number, 7)
        await ctx.tool(any_number, "7")
    journal = services_of(rt).effects.journal
    assert key_digest(7) != key_digest("7")
    for key in (7, "7"):
        assert journal.state_of(f"g:pay.any_number:{key_digest(key)}") is not None


async def test_a_failing_key_function_names_the_tool() -> None:
    rt = runtime(registered=[broken_key])
    async with rt.run("r1") as ctx:
        with pytest.raises(
            SdkError, match="pay.broken_key: key function raised KeyError"
        ) as caught:
            await ctx.tool(broken_key, "A")
    assert isinstance(caught.value.__cause__, KeyError)
    assert not isinstance(caught.value, EffectIdConflict)


async def test_a_completed_effect_conflict_reports_its_state() -> None:
    rt = runtime()
    async with rt.run("r1") as ctx:
        await ctx.tool(global_charge, "A-1")
        with pytest.raises(EffectIdConflict, match="already completed") as caught:
            await ctx.tool(global_charge, "A-1")
    assert caught.value.state is EffectState.CONFIRMED
    assert caught.value.effect_id == f"g:pay.global_charge:{key_digest('A-1')}"


async def test_an_unknown_outcome_conflict_does_not_suggest_a_new_key() -> None:
    rt = runtime(registered=[slow])
    async with rt.run("r1") as ctx:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(ctx.tool(slow, "T-1"), 0.05)
    async with rt.run("r2") as ctx:
        with pytest.raises(EffectIdConflict, match="outcome unknown; do not retry") as caught:
            await ctx.tool(slow, "T-1")
    assert caught.value.state is EffectState.UNKNOWN
    assert "state unknown" in str(caught.value)
    assert "distinguishing" not in str(caught.value)
    assert charged == ["T-1"]


async def test_an_in_progress_conflict_reports_the_dispatched_state() -> None:
    rt = runtime(registered=[slow])
    async with rt.run("r1") as ctx:
        running = asyncio.create_task(ctx.tool(slow, "T-1"))
        await run_ready_tasks()
        with pytest.raises(EffectIdConflict, match="do not retry") as caught:
            await ctx.tool(slow, "T-1")
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
    assert caught.value.state is EffectState.DISPATCHED


async def test_settled_per_call_records_leave_the_memory_journal_with_the_run() -> None:
    lookups.clear()
    journal = InMemoryJournal()
    rt = runtime(journal, [search, unkeyed, run_charge, global_charge])
    for index in range(50):
        async with rt.run(f"run-{index}") as ctx:
            await ctx.tool(search, "q")
            await ctx.tool(unkeyed, "A")
            assert len(journal._call_ids) == 1
    assert journal._histories == {} and journal._meta == {} and journal._call_ids == {}
    async with rt.run("keyed") as ctx:
        await ctx.tool(run_charge, "A")
        await ctx.tool(global_charge, "A")
    assert len(journal._histories) == 2


def test_discard_settled_calls_keeps_unsettled_and_keyed_records() -> None:
    journal = InMemoryJournal()
    meta = EffectMeta((OperationKind.TOOL_CALL, "pay", "x"), "d", RecoveryMode.NONE)
    for effect_id in ("c:k1:pay.x:1", "c:k1:pay.x:2", "c:k2:pay.x:1", "r:k1:pay.x:h", "g:pay.x:h"):
        journal.begin(effect_id, meta)
        journal.append(effect_id, EffectState.AUTHORIZED)
        journal.append(effect_id, EffectState.DISPATCHED)
    journal.append("c:k1:pay.x:1", EffectState.CONFIRMED)
    journal.append("c:k1:pay.x:2", EffectState.UNKNOWN)
    journal.append("r:k1:pay.x:h", EffectState.CONFIRMED)
    journal.append("g:pay.x:h", EffectState.CONFIRMED)
    assert journal.discard_settled_calls("k1") == 1
    assert journal.state_of("c:k1:pay.x:1") is None
    assert journal.state_of("c:k1:pay.x:2") is EffectState.UNKNOWN
    assert journal.state_of("c:k2:pay.x:1") is EffectState.DISPATCHED
    assert journal.state_of("r:k1:pay.x:h") is EffectState.CONFIRMED
    assert journal.state_of("g:pay.x:h") is EffectState.CONFIRMED
    assert journal.discard_settled_calls("k1") == 0
    assert journal.discard_settled_calls("absent") == 0


def test_a_memory_journal_refuses_to_begin_in_another_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    journal = InMemoryJournal()
    meta = EffectMeta((OperationKind.TOOL_CALL, "pay", "x"), "d", RecoveryMode.NONE)
    journal.begin("before", meta)
    monkeypatch.setattr(os, "getpid", lambda: journal._owner_pid + 1)
    with pytest.raises(JournalUnavailable, match="InMemoryJournal: created in process"):
        journal.begin("after", meta)
    assert journal.state_of("after") is None


@FORKING
def test_a_forked_child_cannot_reuse_the_parents_memory_journal() -> None:
    rt = runtime()

    async def charge() -> str:
        async with rt.run("r1") as ctx:
            await ctx.tool(global_charge, "AFTER-FORK")
        return "ran"

    read_end, write_end = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            outcome = asyncio.run(charge())
        except BaseException as error:
            outcome = type(error).__name__
        os.write(write_end, outcome.encode())
        os._exit(0)
    os.close(write_end)
    os.waitpid(pid, 0)
    assert os.read(read_end, 200).decode() == "JournalUnavailable"
    os.close(read_end)
    assert charged == []


async def test_bridge_effect_ids_follow_the_run_identity_on_a_memory_journal() -> None:
    from motif.agent.bridge.tools import mediated_function

    rt = runtime()
    for _ in range(2):
        async with rt.run("same") as ctx:
            call = mediated_function(ctx, unkeyed)
            await call(order="A")
            assert (
                services_of(rt).effects.journal.state_of(
                    f"c:{frame_of(ctx).run.identity.key}:pay.unkeyed:1"
                )
                is not None
            )
    assert charged == ["A", "A"]
