import asyncio
import threading
import time
import warnings
from dataclasses import replace
from typing import Any

import pytest

from motif.agent.core.audit import AuditEventType
from motif.agent.core.digest import UnverifiableValue
from motif.agent.core.effects.errors import (
    EffectAlreadyRecorded,
    IllegalTransition,
    JournalUnavailable,
)
from motif.agent.core.effects.journal import EffectMeta
from motif.agent.core.effects.managed import ManagedEffect
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.sdk import (
    AgentRegistry,
    Context,
    EffectIdConflict,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    NativeBackend,
    PolicyLayer,
    Registered,
    Runtime,
    SdkError,
    SecurityConfig,
    register,
)
from motif.agent.sdk.agents.tool_keys import key_digest
from motif.agent.sdk.errors import ExperimentalWarning
from motif.agent.sdk.execution.backend import (
    AgentFunction,
    BackendError,
    RunState,
    _admit_experimental,
)
from motif.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from motif.agent.sdk.security.config import ENVIRONMENT_VARIABLE, PRODUCTION
from motif.agent.sdk.testing import RecordedEvents

charged: list[tuple[str, int]] = []


@register("pay", "charge", key="order", key_scope="global")
async def charge_once(order: str, amount: int) -> dict[str, int]:
    charged.append((order, amount))
    return {"charged": amount}


@register("pay", "reserve", key_scope="run", key="order")
async def reserve_in_run(order: str, amount: int) -> dict[str, int]:
    charged.append((order, amount))
    return {"reserved": amount}


@register("pay", "refund")
async def refund(order: str) -> dict[str, str]:
    charged.append((order, -1))
    return {"refunded": order}


REGISTERED: list[Registered[..., Any]] = [charge_once, reserve_in_run, refund]
GLOBAL_ID = f"g:pay.charge:{key_digest('o1')}"
RUN_SCOPED_ID = f"r:run-1:pay.reserve:{key_digest('o1')}"


async def global_agent(ctx: Context, amount: int = 5) -> Any:
    try:
        return await ctx.tool(charge_once, order="o1", amount=amount)
    except EffectIdConflict as conflict:
        return {"conflict": None if conflict.state is None else conflict.state.value}


async def run_scoped_agent(ctx: Context) -> Any:
    return await ctx.tool(reserve_in_run, order="o1", amount=3)


async def repeating_agent(ctx: Context) -> Any:
    await ctx.tool(refund, order="o1", effect_id="refund-1")
    try:
        await ctx.tool(refund, order="o1", effect_id="refund-1")
    except EffectIdConflict as conflict:
        return {"conflict": None if conflict.state is None else conflict.state.value}
    return {"conflict": "none raised"}


async def explicit_agent(ctx: Context) -> Any:
    return await ctx.tool(refund, order="o1", effect_id="b.c:k")


async def reserved_agent(ctx: Context) -> Any:
    return await ctx.call("pay", "refund", {"order": "o1"}, effect_id=GLOBAL_ID)


async def many_agent(ctx: Context, count: int) -> Any:
    for index in range(count):
        await ctx.tool(refund, order=f"o{index}", effect_id=f"refund-{index}")
    return {"count": count}


AGENTS: dict[str, AgentFunction] = {
    "global": global_agent,
    "run_scoped": run_scoped_agent,
    "repeating": repeating_agent,
    "explicit": explicit_agent,
    "reserved": reserved_agent,
    "many": many_agent,
}


def backend_on(
    journal: InMemoryJournal, store: InMemoryRunStore, events: RecordedEvents | None = None
) -> JournaledBackend:
    agents = AgentRegistry()
    for name, function in AGENTS.items():
        agents.register(name, function)
    runtime = Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal,
        registered=REGISTERED,
        observers=() if events is None else [events],
    )
    return JournaledBackend(runtime, agents, journal=journal, store=store)


def interrupt(store: InMemoryRunStore, run_id: str, *, forget_effects: bool = False) -> None:
    record = store.load(run_id)
    assert record is not None
    interrupted = ExecutionResult(run_id, ExecutionStatus.INTERRUPTED, None, "interrupted")
    effects = {} if forget_effects else record.effects
    store.save(replace(record, state=RunState.INTERRUPTED, result=interrupted, effects=effects))


def move_record(journal: InMemoryJournal, source: str, target: str) -> None:
    states = journal.history(source)
    meta = journal.meta_of(source)
    journal._forget(source)
    journal.begin(target, meta)
    for state in states[1:]:
        journal.append(target, state)


@pytest.fixture(autouse=True)
def nothing_charged() -> None:
    charged.clear()


async def test_a_global_key_runs_once_across_runs_and_reports_the_recorded_state() -> None:
    journal = InMemoryJournal()
    backend = backend_on(journal, InMemoryRunStore())
    first = await backend.run(ExecutionRequest("run-1", "global"))
    second = await backend.run(ExecutionRequest("run-2", "global"))
    assert first.output == {"charged": 5}
    assert second.status is ExecutionStatus.COMPLETED
    assert second.output == {"conflict": "confirmed"}
    assert charged == [("o1", 5)]
    assert journal.state_of(GLOBAL_ID) is EffectState.CONFIRMED


async def test_a_global_key_recorded_with_other_content_is_refused_in_another_run() -> None:
    journal = InMemoryJournal()
    backend = backend_on(journal, InMemoryRunStore())
    await backend.run(ExecutionRequest("run-1", "global"))
    second = await backend.run(ExecutionRequest("run-2", "global", {"amount": 9}))
    assert second.status is ExecutionStatus.FAILED
    assert second.error is not None and "RetryNotSafe" in second.error
    assert charged == [("o1", 5)]


async def test_a_key_recorded_with_other_content_is_refused_with_an_audited_failure() -> None:
    journal = InMemoryJournal()
    events = RecordedEvents()
    backend = backend_on(journal, InMemoryRunStore(), events)
    await backend.run(ExecutionRequest("run-1", "global"))
    second = await backend.run(ExecutionRequest("run-2", "global", {"amount": 9}))
    assert second.error is not None and "differs from its recorded intent" in second.error
    failed = [
        (event.run_id, event.reason_code, event.attributes.get("effect_id"))
        for event in events.events
        if event.event_type is AuditEventType.OPERATION_FAILED
    ]
    assert failed == [("run-2", "RetryNotSafe", GLOBAL_ID)]


async def test_a_global_effect_of_unknown_outcome_puts_another_run_under_review() -> None:
    journal = InMemoryJournal()
    backend = backend_on(journal, InMemoryRunStore())
    await backend.run(ExecutionRequest("run-1", "global"))
    meta = journal.meta_of(GLOBAL_ID)
    journal._forget(GLOBAL_ID)
    journal.begin(GLOBAL_ID, meta)
    for state in (EffectState.AUTHORIZED, EffectState.DISPATCHED, EffectState.UNKNOWN):
        journal.append(GLOBAL_ID, state)
    second = await backend.run(ExecutionRequest("run-2", "global"))
    assert second.status is ExecutionStatus.REVIEW_REQUIRED
    assert second.output == {"conflict": "unknown"}
    assert charged == [("o1", 5)]


async def test_a_resumed_run_replays_its_own_global_effect() -> None:
    journal = InMemoryJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    await backend.run(ExecutionRequest("run-1", "global"))
    interrupt(store, "run-1")
    resumed = await backend.resume("run-1")
    assert resumed.status is ExecutionStatus.COMPLETED
    assert resumed.output == {"charged": 5}
    assert charged == [("o1", 5)]


async def test_a_run_scoped_key_runs_once_per_run_and_is_replayed_on_resume() -> None:
    journal = InMemoryJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    await backend.run(ExecutionRequest("run-1", "run_scoped"))
    await backend.run(ExecutionRequest("run-2", "run_scoped"))
    assert charged == [("o1", 3), ("o1", 3)]
    assert journal.state_of(RUN_SCOPED_ID) is EffectState.CONFIRMED
    assert journal.state_of(f"run-1/{RUN_SCOPED_ID}") is None
    interrupt(store, "run-1")
    resumed = await backend.resume("run-1")
    assert resumed.output == {"reserved": 3}
    assert charged == [("o1", 3), ("o1", 3)]


async def test_a_repeated_explicit_id_reports_the_recorded_state() -> None:
    journal = InMemoryJournal()
    backend = backend_on(journal, InMemoryRunStore())
    result = await backend.run(ExecutionRequest("run-1", "repeating"))
    assert result.output == {"conflict": "confirmed"}
    assert charged == [("o1", -1)]
    assert journal.state_of("run-1/refund-1") is EffectState.CONFIRMED


async def test_a_generated_effect_recorded_under_the_run_prefix_is_not_run_again() -> None:
    journal = InMemoryJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    await backend.run(ExecutionRequest("run-1", "run_scoped"))
    await backend.run(ExecutionRequest("run-3", "global"))
    move_record(journal, RUN_SCOPED_ID, f"run-1/{RUN_SCOPED_ID}")
    move_record(journal, GLOBAL_ID, f"run-3/{GLOBAL_ID}")
    interrupt(store, "run-1", forget_effects=True)
    interrupt(store, "run-3")
    first = await backend.resume("run-1")
    third = await backend.resume("run-3")
    assert first.status is ExecutionStatus.REVIEW_REQUIRED
    assert third.output == {"charged": 5}
    assert charged == [("o1", 3), ("o1", 5)]
    assert journal.state_of(RUN_SCOPED_ID) is None
    assert journal.state_of(GLOBAL_ID) is None


async def test_a_run_id_that_looks_like_a_generated_prefix_cannot_reach_a_generated_id() -> None:
    journal = InMemoryJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    result = await backend.run(ExecutionRequest("g:a", "explicit"))
    assert result.status is ExecutionStatus.COMPLETED
    assert journal.state_of("g%3Aa/b.c:k") is EffectState.CONFIRMED
    assert journal.state_of("g:a/b.c:k") is None


async def test_an_explicit_effect_recorded_under_the_unencoded_run_id_is_not_run_again() -> None:
    journal = InMemoryJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    await backend.run(ExecutionRequest("tenant:7", "explicit"))
    move_record(journal, "tenant%3A7/b.c:k", "tenant:7/b.c:k")
    interrupt(store, "tenant:7")
    resumed = await backend.resume("tenant:7")
    assert resumed.status is ExecutionStatus.COMPLETED
    assert charged == [("o1", -1)]
    assert journal.state_of("tenant%3A7/b.c:k") is None


async def test_an_explicit_id_with_a_reserved_prefix_is_refused() -> None:
    journal = InMemoryJournal()
    backend = backend_on(journal, InMemoryRunStore())
    result = await backend.run(ExecutionRequest("run-1", "reserved"))
    assert result.status is ExecutionStatus.FAILED
    assert result.error is not None and SdkError.__name__ in result.error
    assert "reserved" in result.error
    assert charged == []
    assert journal.unfinished() == ()
    assert journal.state_of(GLOBAL_ID) is None


class SlowReadJournal(InMemoryJournal):
    blocking = True

    def __init__(self) -> None:
        super().__init__()
        self.delay = 0.0
        self.readers: list[int] = []

    def _slow(self) -> None:
        self.readers.append(threading.get_ident())
        if self.delay:
            time.sleep(self.delay)

    def state_of(self, effect_id: str) -> EffectState | None:
        self._slow()
        return super().state_of(effect_id)

    def meta_of(self, effect_id: str) -> EffectMeta:
        self._slow()
        return super().meta_of(effect_id)


async def test_a_blocking_journal_is_read_off_the_loop_while_the_loop_keeps_ticking() -> None:
    count = 30
    delay = 0.005
    journal = SlowReadJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    request = ExecutionRequest("run-1", "many", {"count": count})
    assert (await backend.run(request)).status is ExecutionStatus.COMPLETED
    interrupt(store, "run-1")
    journal.readers.clear()
    journal.delay = delay
    worst = 0.0
    stopped = False

    async def ticker() -> None:
        nonlocal worst
        last = time.perf_counter()
        while not stopped:
            await asyncio.sleep(0.001)
            now = time.perf_counter()
            worst = max(worst, now - last)
            last = now

    watcher = asyncio.create_task(ticker())
    await asyncio.sleep(0.01)
    worst = 0.0
    started = time.perf_counter()
    resumed = await backend.resume("run-1")
    elapsed = time.perf_counter() - started
    stopped = True
    await watcher
    assert resumed.status is ExecutionStatus.COMPLETED
    assert len(charged) == count
    assert len(journal.readers) >= 2 * count
    assert elapsed > 2 * count * delay
    assert worst < elapsed / 4
    assert threading.get_ident() not in journal.readers
    assert len(set(journal.readers)) == 1


async def test_a_journal_that_does_not_declare_blocking_is_read_on_the_loop_thread() -> None:
    class TracedJournal(SlowReadJournal):
        blocking = False

    journal = TracedJournal()
    backend = backend_on(journal, InMemoryRunStore())
    await backend.run(ExecutionRequest("run-1", "many", {"count": 2}))
    assert set(journal.readers) == {threading.get_ident()}


async def test_the_journal_read_runs_on_the_thread_that_writes_a_blocking_journal() -> None:
    journal = SlowReadJournal()
    backend = backend_on(journal, InMemoryRunStore())
    effects: ManagedEffect = backend._runtime.effects
    writers: list[int] = []
    original = journal.begin

    def traced_begin(effect_id: str, meta: EffectMeta) -> None:
        writers.append(threading.get_ident())
        original(effect_id, meta)

    journal.begin = traced_begin  # type: ignore[method-assign]
    await backend.run(ExecutionRequest("run-1", "many", {"count": 1}))
    assert await effects.read_journal(lambda held: held.state_of("run-1/refund-0")) is (
        EffectState.CONFIRMED
    )
    assert set(writers) == set(journal.readers)
    assert threading.get_ident() not in journal.readers


ROUTE = (OperationKind.TOOL_CALL, "pay", "refund")


def refuse_with_a_bare_record_conflict(
    backend: JournaledBackend,
    refusal: IllegalTransition | None = None,
) -> Runtime:
    runtime = backend._runtime

    async def conflicting(*args: Any, **kwargs: Any) -> Any:
        raise refusal or EffectAlreadyRecorded("refund-1", module="journal")

    runtime.effects.run = conflicting  # type: ignore[method-assign]
    return runtime


async def test_a_bare_record_conflict_reads_the_recorded_state_off_the_loop() -> None:
    journal = SlowReadJournal()
    runtime = refuse_with_a_bare_record_conflict(backend_on(journal, InMemoryRunStore()))
    journal.begin("refund-1", EffectMeta(ROUTE, "a" * 64, RecoveryMode.NONE))
    journal.append("refund-1", EffectState.AUTHORIZED)
    journal.readers.clear()
    async with runtime.run("run-1") as ctx:
        with pytest.raises(EffectIdConflict, match="state authorized"):
            await ctx.tool(refund, order="o1", effect_id="refund-1")
    assert journal.readers
    assert threading.get_ident() not in journal.readers


async def test_only_a_typed_record_conflict_becomes_an_effect_id_conflict() -> None:
    worded = IllegalTransition("journal: effect: 'refund-1' already has a record")
    runtime = refuse_with_a_bare_record_conflict(
        backend_on(InMemoryJournal(), InMemoryRunStore()), worded
    )
    async with runtime.run("run-1") as ctx:
        with pytest.raises(IllegalTransition) as raised:
            await ctx.tool(refund, order="o1", effect_id="refund-1")
    assert raised.value is worded


class UnreadableJournal(InMemoryJournal):
    def __init__(self, failure: Exception) -> None:
        super().__init__()
        self.failure = failure

    def state_of(self, effect_id: str) -> EffectState | None:
        raise self.failure


async def test_an_unavailable_journal_reports_the_recorded_state_as_not_readable() -> None:
    journal = UnreadableJournal(JournalUnavailable("journal: down"))
    runtime = refuse_with_a_bare_record_conflict(backend_on(journal, InMemoryRunStore()))
    async with runtime.run("run-1") as ctx:
        with pytest.raises(EffectIdConflict, match="not readable"):
            await ctx.tool(refund, order="o1", effect_id="refund-1")


async def test_a_failing_state_read_that_is_not_an_outage_is_raised() -> None:
    journal = UnreadableJournal(LookupError("journal: broken read"))
    runtime = refuse_with_a_bare_record_conflict(backend_on(journal, InMemoryRunStore()))
    with pytest.raises(LookupError, match="broken read"):
        async with runtime.run("run-1") as ctx:
            await ctx.tool(refund, order="o1", effect_id="refund-1")


late_gate: list[asyncio.Event] = []


@register("mail", "send")
async def slow_send(to: str) -> dict[str, str]:
    if late_gate:
        await late_gate[0].wait()
    else:
        await asyncio.sleep(0.05)
    charged.append((to, 0))
    return {"sent": to}


async def straggling_agent(ctx: Context) -> Any:
    straggler = asyncio.create_task(ctx.tool(slow_send, to="a", effect_id="late-1"))
    STRAGGLERS.append(straggler)
    await asyncio.sleep(0)
    return {"returned": True}


STRAGGLERS: list["asyncio.Task[Any]"] = []


def straggling_backends(
    events: RecordedEvents, closing_seconds: float
) -> tuple[NativeBackend, JournaledBackend, InMemoryJournal, InMemoryRunStore]:
    agents = AgentRegistry()
    agents.register("straggling", straggling_agent)
    journal = InMemoryJournal()
    store = InMemoryRunStore()
    runtime = Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal,
        registered=[slow_send],
        observers=[events],
    )
    native = NativeBackend(runtime, agents, closing_seconds=closing_seconds)
    journaled = JournaledBackend(
        runtime, agents, journal=journal, store=store, closing_seconds=closing_seconds
    )
    return native, journaled, journal, store


@pytest.fixture(autouse=True)
def no_stragglers() -> None:
    STRAGGLERS.clear()
    late_gate.clear()


@pytest.mark.parametrize("kind", ["native", "journaled"])
async def test_a_backend_waits_for_work_the_agent_left_running_before_it_ends_the_run(
    kind: str,
) -> None:
    events = RecordedEvents()
    native, journaled, _, store = straggling_backends(events, 5.0)
    backend = native if kind == "native" else journaled
    result = await backend.run(ExecutionRequest("run-1", "straggling"))
    assert result.status is ExecutionStatus.COMPLETED
    assert STRAGGLERS[0].done()
    assert charged == [("a", 0)]
    types = events.types()
    assert types[-1] is AuditEventType.RUN_COMPLETED
    assert AuditEventType.OPERATION_COMPLETED in types
    await asyncio.sleep(0.1)
    assert events.types() == types
    if kind == "journaled":
        record = store.load("run-1")
        assert record is not None
        assert record.effects["late-1"].state is EffectState.CONFIRMED


async def test_work_that_outlives_the_closing_time_is_cancelled_and_puts_the_run_under_review() -> (
    None
):
    events = RecordedEvents()
    _, journaled, journal, _ = straggling_backends(events, 0.05)
    late_gate.append(asyncio.Event())
    result = await journaled.run(ExecutionRequest("run-1", "straggling"))
    assert STRAGGLERS[0].cancelled()
    assert charged == []
    assert result.status is ExecutionStatus.REVIEW_REQUIRED
    assert journal.state_of("run-1/late-1") is EffectState.UNKNOWN
    types = events.types()
    assert types[-1] is AuditEventType.RUN_COMPLETED
    late_gate[0].set()
    await asyncio.sleep(0.05)
    assert events.types() == types


class LosesConfirmation(InMemoryJournal):
    def append(self, effect_id: str, state: EffectState) -> None:
        if state is EffectState.CONFIRMED:
            raise OSError("disk full")
        super().append(effect_id, state)


async def test_an_effect_whose_confirmation_is_not_recorded_is_unknown_and_recovered() -> None:
    journal = LosesConfirmation()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    result = await backend.run(ExecutionRequest("run-1", "global", {}))
    assert charged == [("o1", 5)]
    assert result.status is ExecutionStatus.REVIEW_REQUIRED
    assert journal.state_of(GLOBAL_ID) is EffectState.DISPATCHED
    assert store.running() == ()
    assert await backend.arecover_interrupted() == ()
    assert journal.state_of(GLOBAL_ID) is EffectState.UNKNOWN


async def test_recovery_leaves_a_run_that_is_still_executing_alone() -> None:
    release = asyncio.Event()
    entered = asyncio.Event()

    async def slow_agent(ctx: Context) -> Any:
        entered.set()
        await release.wait()
        return {"done": True}

    journal = InMemoryJournal()
    store = InMemoryRunStore()
    backend = backend_on(journal, store)
    backend._agents.register("slow", slow_agent)
    running = asyncio.create_task(backend.run(ExecutionRequest("run-1", "slow", {})))
    await entered.wait()
    assert await backend.arecover_interrupted() == ()
    release.set()
    assert (await running).status is ExecutionStatus.COMPLETED


@pytest.mark.parametrize(
    ("status", "output", "error", "message"),
    [
        (ExecutionStatus.COMPLETED, 1, "late", "a completed run has no error"),
        (ExecutionStatus.FAILED, None, None, "ended failed says why"),
        (ExecutionStatus.REVIEW_REQUIRED, 1, None, "ended review_required says why"),
        (ExecutionStatus.INTERRUPTED, 1, "stopped", "ended interrupted has no output"),
    ],
)
def test_an_execution_result_holds_only_its_status_fields(
    status: ExecutionStatus, output: object, error: str | None, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        ExecutionResult("r", status, output, error)


def test_a_request_too_deep_to_read_back_is_refused_before_it_is_stored() -> None:
    deep: Any = []
    for _ in range(300):
        deep = [deep]
    with pytest.raises(UnverifiableValue, match="nested deeper than 256"):
        ExecutionRequest("deep", "agent", {"x": deep})


def test_the_journaled_backend_says_it_is_experimental() -> None:
    with pytest.warns(ExperimentalWarning, match="JournaledBackend is experimental"):
        backend_on(InMemoryJournal(), InMemoryRunStore())


def test_production_refuses_the_journaled_backend_unless_it_is_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENVIRONMENT_VARIABLE, PRODUCTION)
    with pytest.raises(BackendError, match="refuses it unless allow_experimental=True"):
        _admit_experimental(allow_experimental=False)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _admit_experimental(allow_experimental=True)


async def test_a_journaled_run_closes_its_resources() -> None:
    backend = backend_on(InMemoryJournal(), InMemoryRunStore())
    closed: list[str] = []

    async def closer(run_id: str) -> None:
        closed.append(run_id)

    backend._runtime.add_run_closer(closer)
    await backend.run(ExecutionRequest("run-1", "global"))
    assert closed == ["run-1"]
