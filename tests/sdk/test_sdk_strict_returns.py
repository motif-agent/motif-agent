import asyncio
import warnings
from collections import namedtuple
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import pytest

from app_support import secure_kwargs
from multi_agent_support import Recorded, counting, node_id
from tystio.agent import App
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.effects.errors import IllegalTransition
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.ports.journal import EffectMeta
from tystio.agent.sdk import (
    Context,
    EffectIdConflict,
    Protection,
    ProtectionStatus,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkError,
    SdkWarning,
    SecurityConfig,
    Verdict,
    agent,
    register,
)
from tystio.agent.sdk.agents.agent_calls import UnreleasedReturn
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.runtime import services_of
from waiting import park, run_ready_tasks

Pair = namedtuple("Pair", ["first", "second"])
LOOKUP_HINT = "for a side-effect-free lookup declare key_scope='call'"
META = EffectMeta((OperationKind.TOOL_CALL, "pay", "charge"), "digest", RecoveryMode.NONE)


def runtime_of(
    agents: Sequence[Any],
    *,
    strict: bool | None = True,
    scope: str = "agent",
    verdict: Verdict = Verdict.PASS,
    audit: Recorded | None = None,
) -> Runtime:
    verifiers = [counting("safe.ok", [], verdict)]
    options: dict[str, Any] = {} if strict is None else {"require_released_returns": strict}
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
            **options,
        )


@agent
async def child(ctx: Context, text: str = "child") -> ReleaseResult:
    return await ctx.release({"text": text})


@agent(requires=["safe.ok"])
async def returns_value(ctx: Context) -> Any:
    result = await ctx.release({"text": "checked"})
    return result.value


@agent(requires=["safe.ok"])
async def returns_raw(ctx: Context) -> dict[str, str]:
    return {"text": "raw, never released"}


@agent(requires=["safe.ok"])
async def returns_decision(ctx: Context) -> str:
    result = await ctx.release({"text": "checked"})
    return result.decision.value


@agent(requires=["safe.ok"])
async def returns_release(ctx: Context) -> ReleaseResult:
    return await ctx.release({"text": "checked"})


@agent(requires=["safe.ok"])
async def returns_nothing(ctx: Context) -> None:
    await ctx.release({"text": "checked"})


@agent(requires=["safe.ok"])
async def returns_containers(ctx: Context) -> Any:
    first = await ctx.release({"n": 1})
    second = await ctx.release({"n": 2})
    return {"all": [first, None, (second,)], "pair": Pair(first, second)}


@agent(requires=["safe.ok"])
async def returns_mixed(ctx: Context) -> Any:
    return [await ctx.release({"n": 1}), "note"]


@agent(requires=["safe.ok"])
async def returns_set(ctx: Context) -> Any:
    await ctx.release({"n": 1})
    return {1, 2}


@agent(requires=["safe.ok"])
async def returns_forged(ctx: Context) -> ReleaseResult:
    return ReleaseResult(ReleaseDecision.RELEASE, None, "forged")


@agent(requires=["safe.ok"])
async def returns_loaded_block(ctx: Context) -> ReleaseResult:
    return ReleaseResult(ReleaseDecision.BLOCK, b'{"text":"smuggled"}', "forged")


@agent(requires=["safe.ok"])
async def returns_handmade(ctx: Context) -> ReleaseResult:
    return ReleaseResult(ReleaseDecision.RELEASE, b'{"text":"handmade"}', "forged")


@agent(requires=["safe.ok"])
async def returns_cycle(ctx: Context) -> Any:
    held: list[Any] = [await ctx.release({"n": 1})]
    held.append(held)
    return held


@agent(requires=["safe.ok"])
async def forwards_child(ctx: Context) -> ReleaseResult:
    return await child(ctx)


@agent(requires=["safe.ok"])
async def forwards_child_value(ctx: Context) -> Any:
    return (await child(ctx)).value


@agent
async def unrequiring(ctx: Context) -> dict[str, str]:
    return {"text": "raw"}


@agent(requires=["safe.ok"])
async def returns_text_key(ctx: Context) -> dict[str, ReleaseResult]:
    return {"any text, not verified": await ctx.release({"text": "checked"})}


@agent(requires=["safe.ok"])
async def returns_number_key(ctx: Context) -> dict[int, ReleaseResult]:
    return {123456789: await ctx.release({"text": "checked"})}


UNRELEASED = [
    returns_value,
    returns_raw,
    returns_decision,
    returns_mixed,
    returns_set,
    returns_number_key,
]
FORGED = [returns_forged, returns_loaded_block]


@pytest.mark.parametrize("scope", ["agent", "union"])
@pytest.mark.parametrize("entry", [*UNRELEASED, *FORGED, forwards_child_value])
async def test_strict_returns_refuse_what_did_not_pass_release(entry: Any, scope: str) -> None:
    audit = Recorded()
    runtime = runtime_of([child, entry], scope=scope, audit=audit)
    with pytest.raises(UnreleasedReturn, match="return the ReleaseResult from ctx.release") as e:
        async with runtime.run("run-1") as ctx:
            await entry(ctx)
    assert isinstance(e.value, SdkError)
    assert f"agent '{node_id(entry)}'" in str(e.value)
    assert str(e.value).startswith("sdk/agents/agent_calls.py: agent ")
    failed = [
        event for event in audit.of(AuditEventType.BLOCK_FAILED) if event.node_id == node_id(entry)
    ]
    assert [event.reason_code for event in failed] == ["UnreleasedReturn"]
    assert audit.of(AuditEventType.RUN_FAILED)[-1].reason_code == "UnreleasedReturn"


async def test_the_refusal_does_not_repeat_the_returned_value() -> None:
    runtime = runtime_of([returns_raw])
    with pytest.raises(UnreleasedReturn) as caught:
        async with runtime.run("run-1") as ctx:
            await returns_raw(ctx)
    assert "never released" not in str(caught.value)
    assert "a str that did not pass ctx.release" in str(caught.value)


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_strict_returns_accept_release_results_none_and_containers(scope: str) -> None:
    runtime = runtime_of(
        [returns_release, returns_nothing, returns_containers, returns_cycle], scope=scope
    )
    async with runtime.run("run-1") as ctx:
        released = await returns_release(ctx)
        assert released.decision is ReleaseDecision.RELEASE
        assert await cast(Any, returns_nothing)(ctx) is None
        held = await returns_containers(ctx)
        assert [r.value for r in held["pair"]] == [{"n": 1}, {"n": 2}]
        assert held["all"][1] is None
        cycle = await returns_cycle(ctx)
        assert cycle[1] is cycle


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_strict_returns_accept_a_withheld_result(scope: str) -> None:
    runtime = runtime_of([returns_release], scope=scope, verdict=Verdict.FAIL)
    async with runtime.run("run-1") as ctx:
        result = await returns_release(ctx)
    assert result.decision is ReleaseDecision.BLOCK
    assert result.content is None


@pytest.mark.parametrize("scope", ["agent", "union"])
@pytest.mark.parametrize("verdict", [Verdict.PASS, Verdict.FAIL])
async def test_strict_returns_accept_the_first_of_many_decisions(
    scope: str, verdict: Verdict
) -> None:
    @agent(requires=["safe.ok"])
    async def decides_many(ctx: Context) -> ReleaseResult:
        first = await ctx.release({"n": 0})
        for number in range(1, 1100):
            await ctx.release({"n": number})
        return first

    runtime = runtime_of([decides_many], scope=scope, verdict=verdict)
    async with runtime.run("run-1") as ctx:
        result = await decides_many(ctx)
    expected = ReleaseDecision.RELEASE if verdict is Verdict.PASS else ReleaseDecision.BLOCK
    assert result.decision is expected


async def test_strict_returns_accept_a_childs_release_once_rejudged() -> None:
    audit = Recorded()
    runtime = runtime_of([child, forwards_child], audit=audit)
    async with runtime.run("run-1") as ctx:
        result = await forwards_child(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert len(audit.of(AuditEventType.RELEASE_DECIDED)) == 2


async def test_union_strict_returns_accept_a_result_decided_in_this_run() -> None:
    runtime = runtime_of([child, forwards_child, returns_handmade], scope="union")
    async with runtime.run("run-1") as ctx:
        result = await forwards_child(ctx)
        assert result.value == {"text": "child"}
        with pytest.raises(UnreleasedReturn, match="this run did not decide"):
            await returns_handmade(ctx)


async def test_union_strict_returns_refuse_a_result_from_another_run() -> None:
    runtime = runtime_of([child, returns_handmade], scope="union")
    async with runtime.run("run-1") as ctx:
        await ctx.release({"text": "handmade"})
    async with runtime.run("run-2") as ctx:
        with pytest.raises(UnreleasedReturn):
            await returns_handmade(ctx)


async def test_agent_scope_rejudges_a_handmade_result_under_strict_returns() -> None:
    runtime = runtime_of([returns_handmade], verdict=Verdict.FAIL)
    async with runtime.run("run-1") as ctx:
        result = await returns_handmade(ctx)
    assert result.decision is ReleaseDecision.BLOCK


async def test_an_agent_without_requires_is_checked_too() -> None:
    runtime = runtime_of([unrequiring])
    async with runtime.run("run-1") as ctx:
        with pytest.raises(UnreleasedReturn, match="did not pass ctx.release"):
            await unrequiring(ctx)


@agent
async def forwards_child_release(ctx: Context) -> ReleaseResult:
    return await child(ctx)


async def test_an_agent_without_requires_may_forward_a_release_its_run_decided() -> None:
    runtime = runtime_of([child, forwards_child_release])
    async with runtime.run("run-1") as ctx:
        result = await forwards_child_release(ctx)
    assert result.decision is ReleaseDecision.RELEASE


def test_a_secure_app_checks_returns_unless_told_otherwise(tmp_path: Path) -> None:
    (tmp_path / "checked").mkdir()
    (tmp_path / "waived").mkdir()
    checked = App.secure(**secure_kwargs(tmp_path / "checked"), summary=False)
    assert services_of(checked.runtime).require_released_returns is True
    waived = App.secure(
        **secure_kwargs(tmp_path / "waived"),
        runtime_options={"require_released_returns": False},
        summary=False,
    )
    assert services_of(waived.runtime).require_released_returns is False
    assert services_of(runtime_of([], strict=None)).require_released_returns is False
    returns = Protection.RELEASED_RETURNS
    assert checked.runtime.security_report().state_of(returns).status is ProtectionStatus.ACTIVE
    report = waived.runtime.security_report()
    assert report.state_of(returns).status is ProtectionStatus.DISABLED
    assert report.weakened


@pytest.mark.parametrize("scope", ["agent", "union"])
@pytest.mark.parametrize("strict", [None, False])
@pytest.mark.parametrize("entry", [*UNRELEASED, *FORGED, forwards_child_value])
async def test_returns_are_not_checked_unless_the_option_is_on(
    entry: Any, strict: bool | None, scope: str
) -> None:
    runtime = runtime_of([child, entry], strict=strict, scope=scope)
    assert services_of(runtime).require_released_returns is False
    async with runtime.run("run-1") as ctx:
        await entry(ctx)


def test_the_option_must_be_a_bool_and_reaches_development() -> None:
    with pytest.raises(ValueError, match="require_released_returns: must be True or False"):
        runtime_of([returns_raw], strict=cast(Any, "yes"))
    with pytest.raises(ValueError, match="allow_agent_cycles: must be True or False"):
        Runtime.development(allow_agent_cycles=cast(Any, 1))
    assert services_of(Runtime.development()).require_released_returns is False
    strict = Runtime.development(require_released_returns=True)
    assert services_of(strict).require_released_returns is True


def app_of(**options: Any) -> App:
    return App.development(audit=None, banner=False, **options)


def test_the_app_passes_the_option_through_runtime_options() -> None:
    app = app_of(runtime_options={"require_released_returns": True})

    @app.check("safe.ok")
    def ok(value: Any, evidence: Any) -> bool:
        return True

    @app.agent(requires=["safe.ok"])
    async def raw(ctx: Context) -> dict[str, str]:
        return {"text": "raw, never released"}

    @app.agent(requires=["safe.ok"])
    async def released(ctx: Context) -> ReleaseResult:
        return await ctx.release({"text": "checked"})

    assert services_of(app.runtime).require_released_returns is True
    with pytest.raises(UnreleasedReturn, match="return the ReleaseResult from ctx.release"):
        app.run("raw")
    assert app.run("released").value == {"text": "checked"}


def test_the_app_default_still_returns_an_unreleased_value() -> None:
    app = app_of()

    @app.check("safe.ok")
    def ok(value: Any, evidence: Any) -> bool:
        return True

    @app.agent(requires=["safe.ok"])
    async def raw(ctx: Context) -> dict[str, str]:
        return {"text": "raw"}

    assert services_of(app.runtime).require_released_returns is False
    app.run("raw")


@register("docs", "find", key_scope="run", key="query")
async def find(query: str) -> dict[str, str]:
    await asyncio.sleep(0)
    return {"query": query}


@register("docs", "slow_find", key_scope="run", key="query")
async def slow_find(query: str) -> dict[str, str]:
    await park()
    return {"query": query}


@register("pay", "once", key="order", key_scope="global")
async def once(order: str) -> dict[str, str]:
    return {"order": order}


@register("pay", "slow_once", key="order", key_scope="global")
async def slow_once(order: str) -> dict[str, str]:
    await park()
    return {"order": order}


def tool_runtime(journal: InMemoryJournal | None = None) -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal,
        registered=[find, slow_find, once, slow_once],
    )


async def test_a_run_scoped_conflict_points_lookups_at_call_scope() -> None:
    runtime = tool_runtime()
    async with runtime.run("r1") as ctx:
        await ctx.tool(find, "q")
        with pytest.raises(EffectIdConflict, match="already completed") as done:
            await ctx.tool(find, "q")
        running = asyncio.create_task(ctx.tool(slow_find, "q"))
        await run_ready_tasks()
        with pytest.raises(EffectIdConflict, match="do not retry with a different key") as busy:
            await ctx.tool(slow_find, "q")
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        with pytest.raises(EffectIdConflict, match="state unknown") as unknown:
            await ctx.tool(slow_find, "q")
    for caught in (done, busy, unknown):
        assert LOOKUP_HINT in str(caught.value)
        assert str(caught.value).count("key_scope='call'") == 1
    assert done.value.state is EffectState.CONFIRMED
    assert busy.value.state is EffectState.DISPATCHED
    assert unknown.value.state is EffectState.UNKNOWN


async def test_a_global_conflict_does_not_suggest_call_scope() -> None:
    runtime = tool_runtime()
    async with runtime.run("r1") as ctx:
        await ctx.tool(once, "A-1")
        with pytest.raises(EffectIdConflict, match="already completed") as done:
            await ctx.tool(once, "A-1")
        running = asyncio.create_task(ctx.tool(slow_once, "A-1"))
        await run_ready_tasks()
        with pytest.raises(EffectIdConflict, match="do not retry") as busy:
            await ctx.tool(slow_once, "A-1")
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
    for caught in (done, busy):
        assert "key_scope" not in str(caught.value)
        assert "lookup" not in str(caught.value)


def settle(journal: InMemoryJournal, effect_id: str, last: EffectState) -> None:
    journal.begin(effect_id, META)
    journal.append(effect_id, EffectState.AUTHORIZED)
    if last is EffectState.ABANDONED:
        journal.append(effect_id, last)
        return
    journal.append(effect_id, EffectState.DISPATCHED)
    journal.append(effect_id, last)


@pytest.mark.parametrize("limit", [0, -1, False, True])
def test_the_settled_limit_must_be_at_least_one(limit: Any) -> None:
    with pytest.raises(ValueError, match="max_settled must be at least 1"):
        InMemoryJournal(max_settled=limit)


def test_the_memory_journal_keeps_everything_by_default() -> None:
    journal = InMemoryJournal()
    assert journal.max_settled is None
    for n in range(300):
        settle(journal, f"e{n}", EffectState.CONFIRMED)
    assert all(journal.state_of(f"e{n}") is EffectState.CONFIRMED for n in range(300))
    with pytest.raises(IllegalTransition, match="already has a record"):
        journal.begin("e0", META)


def test_the_settled_limit_drops_the_oldest_settled_records() -> None:
    journal = InMemoryJournal(max_settled=2)
    settle(journal, "a", EffectState.CONFIRMED)
    settle(journal, "b", EffectState.FAILED)
    with pytest.raises(IllegalTransition, match="already has a record"):
        journal.begin("a", META)
    settle(journal, "c", EffectState.ABANDONED)
    assert journal.state_of("a") is None
    with pytest.raises(KeyError):
        journal.meta_of("a")
    assert journal.state_of("b") is EffectState.FAILED
    assert journal.state_of("c") is EffectState.ABANDONED
    journal.begin("a", META)
    assert journal.history("a") == (EffectState.INTENT_RECORDED,)


def test_the_settled_limit_never_drops_open_or_unresolved_records() -> None:
    journal = InMemoryJournal(max_settled=1)
    journal.begin("intent", META)
    journal.begin("authorized", META)
    journal.append("authorized", EffectState.AUTHORIZED)
    journal.begin("dispatched", META)
    journal.append("dispatched", EffectState.AUTHORIZED)
    journal.append("dispatched", EffectState.DISPATCHED)
    settle(journal, "unknown", EffectState.UNKNOWN)
    settle(journal, "review", EffectState.UNKNOWN)
    journal.append("review", EffectState.HUMAN_REVIEW)
    for n in range(50):
        settle(journal, f"done{n}", EffectState.CONFIRMED)
    assert journal.state_of("intent") is EffectState.INTENT_RECORDED
    assert journal.state_of("authorized") is EffectState.AUTHORIZED
    assert journal.state_of("dispatched") is EffectState.DISPATCHED
    assert journal.state_of("unknown") is EffectState.UNKNOWN
    assert journal.state_of("review") is EffectState.HUMAN_REVIEW
    assert journal.state_of("done48") is None
    assert journal.state_of("done49") is EffectState.CONFIRMED
    assert set(journal.unfinished()) == {"intent", "authorized", "dispatched"}
    for effect_id in ("intent", "authorized", "dispatched", "unknown", "review"):
        with pytest.raises(IllegalTransition, match="already has a record"):
            journal.begin(effect_id, META)


def test_a_failed_record_that_is_retried_stops_counting_as_settled() -> None:
    journal = InMemoryJournal(max_settled=1)
    settle(journal, "retry", EffectState.FAILED)
    journal.append("retry", EffectState.AUTHORIZED)
    settle(journal, "x", EffectState.CONFIRMED)
    settle(journal, "y", EffectState.CONFIRMED)
    assert journal.state_of("retry") is EffectState.AUTHORIZED
    assert journal.state_of("x") is None
    journal.append("retry", EffectState.DISPATCHED)
    journal.append("retry", EffectState.CONFIRMED)
    assert journal.state_of("y") is None
    assert journal.state_of("retry") is EffectState.CONFIRMED


def test_the_order_is_by_settling_not_by_beginning() -> None:
    journal = InMemoryJournal(max_settled=1)
    journal.begin("early", META)
    settle(journal, "late", EffectState.CONFIRMED)
    journal.append("early", EffectState.ABANDONED)
    assert journal.state_of("late") is None
    assert journal.state_of("early") is EffectState.ABANDONED


def test_dropped_per_call_records_leave_the_run_index() -> None:
    journal = InMemoryJournal(max_settled=1)
    settle(journal, "c:run:docs.search:1", EffectState.CONFIRMED)
    settle(journal, "c:run:docs.search:2", EffectState.CONFIRMED)
    assert journal._call_ids == {"run": {"c:run:docs.search:2"}}
    settle(journal, "other", EffectState.CONFIRMED)
    assert journal._call_ids == {}
    assert journal.discard_settled_calls("run") == 0
    settle(journal, "c:run:docs.search:3", EffectState.CONFIRMED)
    assert journal.discard_settled_calls("run") == 1
    assert len(journal._settled) == 0
    assert journal._histories == {}


def test_the_file_journal_index_is_never_capped(tmp_path: Path) -> None:
    journal = FileEffectJournal(tmp_path / "effects.log")
    assert journal._effects.max_settled is None
    for n in range(40):
        journal.begin(f"e{n}", META)
        journal.append(f"e{n}", EffectState.ABANDONED)
    with pytest.raises(IllegalTransition, match="already has a record"):
        journal.begin("e0", META)


async def test_a_capped_journal_lets_a_dropped_run_key_run_again() -> None:
    runtime = tool_runtime(InMemoryJournal(max_settled=1))
    async with runtime.run("r1") as ctx:
        await ctx.tool(find, "q")
        with pytest.raises(EffectIdConflict):
            await ctx.tool(find, "q")
        await ctx.tool(find, "other")
        assert await ctx.tool(find, "q") == {"query": "q"}


def test_the_app_accepts_a_capped_memory_journal() -> None:
    journal = InMemoryJournal(max_settled=2)
    app = app_of(journal=journal)
    seen: list[str] = []

    @app.tool(name="docs.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        seen.append(query)
        return [query]

    @app.agent
    async def many(ctx: Context) -> int:
        for n in range(6):
            await ctx.tool(search, f"q{n}")
        with pytest.raises(EffectIdConflict):
            await ctx.tool(search, "q5")
        await ctx.tool(search, "q0")
        return len(seen)

    assert services_of(app.runtime).journal is journal
    app.run("many")
    assert seen == ["q0", "q1", "q2", "q3", "q4", "q5", "q0"]
    assert len(journal._histories) == 2


async def test_strict_returns_accept_any_text_key_which_is_not_verified() -> None:
    runtime = runtime_of([returns_text_key])
    async with runtime.run("run-1") as ctx:
        held = await returns_text_key(ctx)
    assert list(held) == ["any text, not verified"]
