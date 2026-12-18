import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from forking_support import FORKING, in_forked_child
from motif.agent._internal.runtime.effects.managed import ManagedEffect
from motif.agent._internal.runtime.effects.registry import InFlightCalls
from motif.agent._internal.runtime.mediation import Kernel
from motif.agent._internal.runtime.runs import forking
from motif.agent._internal.runtime.runs.offload import (
    SerialThread,
    WorkAbandoned,
    serial_thread_for,
)
from motif.agent._internal.runtime.runs.run_identity import ExternalRunId, OpenRuns, RunSequence
from motif.agent.adapters.journal.memory import InMemoryJournal
from motif.agent.kernel.digest import snapshot_of
from motif.agent.kernel.effects.errors import IllegalTransition, JournalUnavailable
from motif.agent.kernel.effects.state import EffectState, LookupResult, RecoveryMode
from motif.agent.kernel.operation import Operation, OperationKind
from motif.agent.ports.journal import EffectMeta
from motif.agent.sdk.execution.development import VirtualClock
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from waiting import park, run_ready_tasks

ROUTE = (OperationKind.TOOL_CALL, "mail", "send")
START = datetime(2026, 1, 1, tzinfo=UTC)
SEQUENCE = RunSequence()
PAYLOAD = {"to": "a"}

pytestmark = FORKING


class TracingJournal(InMemoryJournal):
    def __init__(self, delay: float = 0.0) -> None:
        super().__init__()
        self.delay = delay
        self.threads: list[tuple[str, int]] = []
        self.gate = threading.Event()
        self.gate.set()
        self.entered = threading.Event()
        self.fail_begin: Exception | None = None

    def _traced(self, name: str) -> None:
        self.threads.append((name, threading.get_ident()))
        self.entered.set()
        self.gate.wait(10)
        if self.delay:
            time.sleep(self.delay)

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        self._traced("begin")
        if self.fail_begin is not None:
            raise self.fail_begin
        super().begin(effect_id, meta)

    def append(self, effect_id: str, state: EffectState) -> None:
        self._traced("append")
        super().append(effect_id, state)

    def unfinished(self) -> tuple[str, ...]:
        self._traced("unfinished")
        return super().unfinished()


class BlockingJournal(TracingJournal):
    blocking = True


def operation(run_key: str) -> Operation:
    return Operation(
        kind=ROUTE[0],
        principal=DEFAULT_PRINCIPAL,
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=snapshot_of(PAYLOAD).digest,
        run_id=run_key,
        operation_id=f"op-{run_key}",
    )


def managed(journal: InMemoryJournal, adapter: Any, **options: Any) -> tuple[ManagedEffect, str]:
    runs = OpenRuns()
    kernel = Kernel(
        adapters={ROUTE: adapter},
        rules=[],
        clock=VirtualClock(),
        permit_ttl=timedelta(seconds=30),
        open_runs=runs,
    )
    issued = SEQUENCE.allocate(ExternalRunId(START, "run-1"))
    runs.admit(issued, max_open=10, max_suspended=10)
    return ManagedEffect(kernel, journal, {}, **options), issued.key


async def echo(content: bytes, op: Operation) -> bytes:
    return b"{}"


async def applied(effect_id: str) -> LookupResult:
    return LookupResult.APPLIED


async def run_one(effects: ManagedEffect, key: str, effect_id: str = "e1") -> EffectState:
    outcome = await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id=effect_id)
    return outcome.state


async def test_a_blocking_journal_is_written_on_one_thread_while_the_loop_keeps_ticking() -> None:
    journal = BlockingJournal(delay=0.005)
    effects, key = managed(journal, echo)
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
    states = await asyncio.gather(*(run_one(effects, key, f"e{index}") for index in range(40)))
    elapsed = time.perf_counter() - started
    stopped = True
    await watcher
    assert set(states) == {EffectState.CONFIRMED}
    assert elapsed > 40 * 4 * 0.005
    assert worst < elapsed / 4
    writers = {ident for _, ident in journal.threads}
    assert len(writers) == 1
    assert threading.get_ident() not in writers
    assert len(journal.threads) == 40 * 4
    for index in range(40):
        assert journal.history(f"e{index}") == (
            EffectState.INTENT_RECORDED,
            EffectState.AUTHORIZED,
            EffectState.DISPATCHED,
            EffectState.CONFIRMED,
        )


async def test_a_journal_that_does_not_declare_blocking_is_called_on_the_loop_thread() -> None:
    journal = TracingJournal()
    effects, key = managed(journal, echo)
    assert await run_one(effects, key) is EffectState.CONFIRMED
    assert {ident for _, ident in journal.threads} == {threading.get_ident()}


async def test_the_effect_does_not_run_before_its_dispatch_record_is_written() -> None:
    journal = BlockingJournal()
    seen: list[EffectState | None] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        seen.append(journal.state_of("e1"))
        return b"{}"

    effects, key = managed(journal, adapter)
    await run_one(effects, key)
    assert seen == [EffectState.DISPATCHED]


async def test_journal_errors_from_the_writer_thread_reach_the_caller() -> None:
    journal = BlockingJournal()
    effects, key = managed(journal, echo)
    journal.fail_begin = OSError("disk full")
    with pytest.raises(
        JournalUnavailable, match="_internal/runtime/effects/access.py: journal: disk full"
    ):
        await run_one(effects, key)
    journal.fail_begin = None
    assert await run_one(effects, key) is EffectState.CONFIRMED
    with pytest.raises(IllegalTransition, match="'e1' already has a record"):
        await run_one(effects, key)


async def test_a_begin_refusal_that_is_not_a_record_conflict_is_raised_unchanged() -> None:
    journal = BlockingJournal()
    effects, key = managed(journal, echo)
    refusal = IllegalTransition("journal: effect: 'e1' already has a record")
    journal.fail_begin = refusal
    with pytest.raises(IllegalTransition) as raised:
        await run_one(effects, key)
    assert raised.value is refusal


async def test_a_cancelled_caller_waits_for_the_write_it_already_handed_over() -> None:
    journal = BlockingJournal()
    called: list[bytes] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        called.append(content)
        return b"{}"

    effects, key = managed(journal, adapter)
    journal.gate.clear()
    task = asyncio.create_task(run_one(effects, key))
    await asyncio.to_thread(journal.entered.wait, 5)
    task.cancel()
    await run_ready_tasks()
    task.cancel()
    await run_ready_tasks()
    assert not task.done()
    assert journal.state_of("e1") is None
    journal.gate.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert journal.state_of("e1") is EffectState.INTENT_RECORDED
    assert called == []
    assert [name for name, _ in journal.threads] == ["begin"]


async def test_a_cancelled_dispatch_is_still_recorded_as_unknown_through_the_thread() -> None:
    async def slow(content: bytes, op: Operation) -> bytes:
        await park()
        return b"{}"

    journal = BlockingJournal()
    effects, key = managed(journal, slow)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(run_one(effects, key), 0.2)
    assert journal.state_of("e1") is EffectState.UNKNOWN


async def test_arecover_goes_through_the_writer_thread() -> None:
    journal = BlockingJournal()
    seen: list[tuple[str, EffectState]] = []
    effects, _ = managed(journal, echo, on_transition=lambda i, r, s: seen.append((i, s)))
    meta = EffectMeta(ROUTE, "0" * 64, RecoveryMode.NONE)
    InMemoryJournal.begin(journal, "a", meta)
    InMemoryJournal.begin(journal, "b", meta)
    InMemoryJournal.append(journal, "b", EffectState.AUTHORIZED)
    InMemoryJournal.append(journal, "b", EffectState.DISPATCHED)
    assert await effects.arecover() == {"a": EffectState.ABANDONED, "b": EffectState.UNKNOWN}
    assert seen == [("a", EffectState.ABANDONED), ("b", EffectState.UNKNOWN)]
    assert threading.get_ident() not in {ident for _, ident in journal.threads}


async def test_managed_effects_on_one_journal_share_one_writer_thread() -> None:
    journal = BlockingJournal()
    first, first_key = managed(journal, echo)
    second, second_key = managed(journal, echo)
    await run_one(first, first_key, "e1")
    await run_one(second, second_key, "e2")
    assert len({ident for _, ident in journal.threads}) == 1
    assert serial_thread_for(journal) is serial_thread_for(journal)
    assert serial_thread_for(journal) is not serial_thread_for(BlockingJournal())


async def test_the_writer_thread_stops_when_idle_and_starts_again() -> None:
    thread = SerialThread(idle_seconds=0.02)
    assert await thread.call(threading.get_ident) != threading.get_ident()
    deadline = time.monotonic() + 5
    while thread.running:
        assert time.monotonic() < deadline
        await asyncio.sleep(0.005)
    assert await thread.call(lambda: 7) == 7
    assert thread.pending == 0
    with pytest.raises(
        ValueError, match="_internal/runtime/runs/offload.py: idle_seconds: must be positive"
    ):
        SerialThread(idle_seconds=0)


def test_a_forked_child_gets_a_new_writer_thread() -> None:
    thread = SerialThread()
    assert asyncio.run(thread.call(lambda: 1)) == 1
    assert thread.running

    def child() -> str:
        async def call() -> int:
            return await asyncio.wait_for(thread.call(lambda: 2), 5)

        return f"{thread.running}:{asyncio.run(call())}"

    assert in_forked_child(child) == "False:2"
    assert asyncio.run(thread.call(lambda: 3)) == 3


async def test_a_write_queued_before_a_fork_is_not_run_in_the_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(forking, "QUIESCE_SECONDS", 0.05)
    journal = BlockingJournal()
    called: list[bytes] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        called.append(content)
        return b"{}"

    effects, key = managed(journal, adapter)
    journal.gate.clear()
    task = asyncio.create_task(run_one(effects, key))
    await asyncio.to_thread(journal.entered.wait, 5)

    writer = serial_thread_for(journal)
    (orphan,) = tuple(writer._pending)

    def child() -> str:
        journal.gate.set()
        time.sleep(0.1)
        failure = orphan.future.exception()
        return (
            f"{type(failure).__name__}:{journal.state_of('e1')}:{len(journal.threads)}:"
            f"{len(called)}:{writer.pending}:{writer.running}"
        )

    report = in_forked_child(child)
    journal.gate.set()
    assert await task is EffectState.CONFIRMED
    assert len(called) == 1
    assert report == f"{WorkAbandoned.__name__}:None:1:0:0:False"


async def test_an_abandoned_write_is_reported_as_journal_unavailable() -> None:
    class Abandoning(SerialThread):
        async def call[R](self, work: Callable[[], R]) -> R:
            raise WorkAbandoned("_internal/runtime/runs/offload.py: call: queued before a fork")

    journal = BlockingJournal()
    effects, key = managed(journal, echo)
    effects._access._offload = Abandoning()
    with pytest.raises(JournalUnavailable, match="queued before a fork") as caught:
        await effects.reconcile("e1", applied)
    assert isinstance(caught.value.__cause__, WorkAbandoned)
    assert journal.threads == []


class UnreferencedJournal:
    __slots__ = ()
    blocking = False
    durable = False


class UnreferencedBlockingJournal:
    __slots__ = ()
    blocking = True
    durable = False


def test_a_journal_without_weak_references_is_refused_rather_than_given_its_own_state() -> None:
    with pytest.raises(
        TypeError,
        match=(
            "^_internal/runtime/effects/registry.py: in_flight_for: "
            "journal must support weak references$"
        ),
    ):
        managed(UnreferencedJournal(), echo)  # type: ignore[arg-type]
    with pytest.raises(
        TypeError,
        match=(
            "^_internal/runtime/runs/offload.py: serial_thread_for: "
            "owner must support weak references$"
        ),
    ):
        managed(UnreferencedBlockingJournal(), echo)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="owner must support weak references"):
        serial_thread_for(1)


@pytest.mark.parametrize("idle", [-1, True, float("nan"), float("inf"), "2"])
def test_the_idle_time_must_be_a_positive_finite_number(idle: Any) -> None:
    with pytest.raises(
        ValueError, match="_internal/runtime/runs/offload.py: idle_seconds: must be positive"
    ):
        SerialThread(idle_seconds=idle)


def test_a_fork_that_cannot_quiesce_is_counted_and_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(forking, "QUIESCE_SECONDS", 0.01)
    quiesce = forking.Quiesce()
    entered = threading.Event()
    leave = threading.Event()

    def busy() -> None:
        with quiesce:
            entered.set()
            leave.wait(5)

    worker = threading.Thread(target=busy)
    worker.start()
    entered.wait(5)
    quiesce.hold_for_fork()
    quiesce.release_in_parent()
    leave.set()
    worker.join()
    assert quiesce.unquiesced_forks == 1
    assert "forking without quiescing" in capsys.readouterr().err
    quiesce.hold_for_fork()
    quiesce.release_in_parent()
    assert quiesce.unquiesced_forks == 1


def test_calls_held_from_many_threads_are_counted_without_losing_any() -> None:
    calls = InFlightCalls()
    rounds = 20_000

    def hold_then_release(effect_id: str) -> None:
        for _ in range(rounds):
            calls.hold(effect_id)
        for _ in range(rounds - 1):
            calls.release(effect_id)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(hold_then_release, ["e1"] * 8))
    assert calls.holders("e1") == 8
    for _ in range(8):
        calls.release("e1")
    assert calls.holders("e1") == 0
