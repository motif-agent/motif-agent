import asyncio
import json
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from forking_support import FORKING, in_forked_child
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.audit.asynchronous import (
    AsyncJsonlAuditSink,
    AsyncOutboxAuditSink,
    AsyncSqliteAuditSink,
    ThreadedAuditSink,
)
from tystio.agent.ext.audit.jsonl import JsonlAuditSink, read_audit_log
from tystio.agent.ext.audit.sqlite import SqliteAuditSink
from tystio.agent.ext.trust.asymmetric import Ed25519Verifier, generate_private_key
from tystio.agent.kernel.audit import AuditEvent, AuditEventType, AuditUnavailable, audit_record
from tystio.agent.kernel.digest import digest_of_bytes
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import DeniedBeforeDispatch, Operation, OperationKind
from tystio.agent.platform import forking
from tystio.agent.platform.authorization import (
    ApprovalLedger,
    ApprovalRequirements,
    approved,
)
from tystio.agent.ports.journal import EffectMeta
from tystio.agent.sdk import (
    AgentRegistry,
    AuditWriteFailed,
    Context,
    ExecutionRequest,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    PolicyLayer,
    RunRecord,
    Runtime,
    SecurityConfig,
    agent,
    block,
    register,
)
from tystio.agent.sdk.audit.emitter import AUDIT_UNAVAILABLE, AuditEmitter
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from tystio.agent.sdk.execution.runtime import services_of
from waiting import run_ready_tasks, until

TOOL_CALLS: list[int] = []


@register("bench", "read")
async def bench_tool(n: int) -> dict[str, int]:
    TOOL_CALLS.append(n)
    return {"n": n}


@block
async def shout(ctx: Context, text: str) -> str:
    return text.upper()


@agent
async def worker(ctx: Context, calls: int = 3) -> dict[str, bool]:
    await shout(ctx, "x")
    for index in range(calls):
        await ctx.call("bench", "read", {"n": index}, effect_id=f"{ctx.run_id}-e{index}")
    return {"ok": True}


class Die(BaseException): ...


def event(
    number: int, event_type: AuditEventType = AuditEventType.OPERATION_COMPLETED
) -> AuditEvent:
    return AuditEvent(
        event_id=f"e{number}",
        timestamp=datetime(2026, 1, 1, 12, number % 60, tzinfo=UTC),
        event_type=event_type,
        run_id="run",
        attributes={"n": str(number)},
    )


class RecordingInner:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self.gate = threading.Event()
        self.gate.set()
        self.entered = threading.Event()
        self.closed = False
        self.fail_on: set[int] = set()
        self.die_on: set[int] = set()
        self.die_types: set[AuditEventType] = set()

    def append(self, event: AuditEvent) -> None:
        self.entered.set()
        self.gate.wait(5)
        number = int(event.attributes.get("n", "-1"))
        if number in self.die_on or event.event_type in self.die_types:
            raise Die()
        if number in self.fail_on:
            raise AuditUnavailable("disk full")
        self.events.append(event)

    def close(self) -> None:
        self.closed = True


class LoopWitnessSink:
    def __init__(self, ticks_per_write: int) -> None:
        self.ticks_per_write = ticks_per_write
        self.events: list[AuditEvent] = []
        self.unwitnessed = 0
        self._ticks = 0
        self._ticked = threading.Condition()

    def tick(self) -> None:
        with self._ticked:
            self._ticks += 1
            self._ticked.notify_all()

    async def append(self, event: AuditEvent) -> None:
        await asyncio.to_thread(self._write, event)

    def _write(self, event: AuditEvent) -> None:
        with self._ticked:
            # Why: the write finishes only after the loop ticks meanwhile, so a loop blocked by
            # the write is caught however slowly the machine runs.
            target = self._ticks + self.ticks_per_write
            if self.unwitnessed or not self._ticked.wait_for(lambda: self._ticks >= target, 2):
                self.unwitnessed += 1
            self.events.append(event)


def fail_closed(runtime: Runtime) -> Runtime:
    services_of(runtime).audit._fail_closed = True
    return runtime


@pytest.fixture(autouse=True)
def reset_calls() -> Iterator[None]:
    TOOL_CALLS.clear()
    yield


async def test_the_event_loop_keeps_ticking_while_slow_writes_are_awaited() -> None:
    sink = LoopWitnessSink(ticks_per_write=3)
    runtime = Runtime.development(agents=[worker], registered=[bench_tool], audit=sink)
    stopped = False

    async def ticker() -> None:
        while not stopped:
            await asyncio.sleep(0.001)
            sink.tick()

    async def one(index: int) -> None:
        async with runtime.run(f"run-{index}") as ctx:
            await worker(ctx, calls=1)

    watcher = asyncio.create_task(ticker())
    try:
        await asyncio.gather(*(one(index) for index in range(50)))
    finally:
        stopped = True
        await watcher
    assert sink.unwitnessed == 0
    assert len(TOOL_CALLS) == 50
    by_run: dict[str, list[AuditEventType]] = {}
    for recorded in sink.events:
        by_run.setdefault(recorded.run_id, []).append(recorded.event_type)
    assert len(by_run) == 50
    for types in by_run.values():
        assert types[0] is AuditEventType.RUN_STARTED
        assert types[-1] is AuditEventType.RUN_COMPLETED


async def test_a_write_is_durable_before_the_tool_is_dispatched() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    seen_at_dispatch: list[tuple[str, ...]] = []

    @register("probe", "read")
    async def probe() -> dict[str, bool]:
        seen_at_dispatch.append(tuple(e.event_type.value for e in inner.events))
        return {"ok": True}

    runtime = Runtime.development(registered=[probe], audit=sink)
    async with runtime.run("run-1") as ctx:
        await ctx.call("probe", "read", {}, effect_id="probe-1")
    await sink.aclose()
    [seen] = seen_at_dispatch
    assert "run.started" in seen
    assert "operation.authorized" in seen
    assert seen[-1] == "operation.authorized"


async def test_a_dead_writer_blocks_dispatch_and_suspends_the_run_when_fail_closed() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    runtime = fail_closed(Runtime.development(registered=[bench_tool], audit=sink))
    inner.die_types = {AuditEventType.OPERATION_AUTHORIZED}
    with pytest.raises(AuditWriteFailed):
        async with runtime.run("run-1") as ctx:
            await ctx.call("bench", "read", {"n": 1}, effect_id="e1")
    assert TOOL_CALLS == []
    assert runtime.suspended_runs() == ("run-1",)
    assert sink.failed
    kinds = [e.event_type for e in inner.events]
    assert AuditEventType.OPERATION_AUTHORIZED not in kinds


async def test_the_guard_reports_audit_unavailable_when_the_writer_is_dead() -> None:
    inner = RecordingInner()
    inner.die_on = {0}
    sink = ThreadedAuditSink(inner)
    emitter = AuditEmitter(
        sink=sink,
        clock=lambda: datetime(2026, 1, 1, tzinfo=UTC),
        fail_closed=True,
        policy_version="v1",
    )
    operation = Operation(
        OperationKind.TOOL_CALL,
        DEFAULT_PRINCIPAL,
        "bench",
        "read",
        "digest",
        run_id="run-1",
        operation_id="op-1",
    )
    with pytest.raises(AuditWriteFailed):
        await emitter.aemit(AuditEventType.RUN_STARTED, "run-1", attributes={"n": "0"})
    assert await emitter.aauthorization_guard(operation) == AUDIT_UNAVAILABLE
    assert await emitter.aapproval_consumed(operation) == AUDIT_UNAVAILABLE
    assert emitter.write_failures == 3


async def test_a_dead_writer_does_not_stop_a_development_posture_run() -> None:
    inner = RecordingInner()
    inner.die_on = {-1}
    sink = ThreadedAuditSink(inner)
    runtime = Runtime.development(registered=[bench_tool], audit=sink)
    async with runtime.run("run-1") as ctx:
        await ctx.call("bench", "read", {"n": 1}, effect_id="e1")
    assert TOOL_CALLS == [1]
    assert services_of(runtime).audit.write_failures > 0


def normalized(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names: dict[str, str] = {}

    def alias(value: str | None) -> str | None:
        if value is None:
            return None
        return names.setdefault(value, f"id{len(names)}")

    rows: list[dict[str, Any]] = []
    for record in records:
        row = {k: v for k, v in record.items() if k not in {"event_id", "timestamp"}}
        for name in ("run_id", "operation_id", "parent_operation_id", "trace_id", "span_id"):
            row[name] = alias(row.get(name))
        attributes = dict(row["attributes"])
        attributes.pop("run_identity", None)
        if "effect_id" in attributes:
            attributes["effect_id"] = alias(attributes["effect_id"])
        row["attributes"] = attributes
        rows.append(row)
    return rows


async def run_workload(audit: Any) -> str:
    runtime = Runtime.development(agents=[worker], registered=[bench_tool], audit=audit)
    async with runtime.run("run-1") as ctx:
        await worker(ctx, calls=4)
        return ctx.run_id


def jsonl_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


async def test_async_jsonl_writes_the_same_event_column_as_the_sync_sink(tmp_path: Path) -> None:
    await run_workload(JsonlAuditSink(tmp_path / "sync.jsonl"))
    async with AsyncJsonlAuditSink(tmp_path / "async.jsonl") as sink:
        await run_workload(sink)
        assert sink.path == tmp_path / "async.jsonl"
    expected = normalized(jsonl_rows(tmp_path / "sync.jsonl"))
    assert len(expected) > 20
    assert normalized(jsonl_rows(tmp_path / "async.jsonl")) == expected
    assert read_audit_log(tmp_path / "async.jsonl").invalid_lines == ()


async def test_async_sqlite_writes_the_same_event_column_as_the_sync_sink(tmp_path: Path) -> None:
    with SqliteAuditSink(tmp_path / "sync.db") as sync:
        sync_run = await run_workload(sync)
        expected = normalized([audit_record(e) for e in sync.events_for_run(sync_run)])
    async with AsyncSqliteAuditSink(tmp_path / "async.db") as sink:
        async_run = await run_workload(sink)
        assert sink.path == tmp_path / "async.db"
        written = normalized([audit_record(e) for e in sink.events_for_run(async_run)])
    assert len(expected) > 20
    assert written == expected


async def test_async_outbox_writes_through_the_log_and_refuses_at_the_limit(
    tmp_path: Path,
) -> None:
    sink = AsyncOutboxAuditSink(JsonlAuditSink(tmp_path / "outbox.jsonl"), max_pending_bytes=1000)
    assert sink.path == tmp_path / "outbox.jsonl"
    assert sink.max_pending_bytes == 1000
    await sink.append(event(1))
    assert 0 < sink.pending_bytes() < 1000
    await sink.append(event(2))
    await sink.append(event(3))
    assert sink.pending_bytes() >= 1000
    with pytest.raises(AuditUnavailable, match="reach the limit"):
        await sink.append(event(4))
    assert not sink.failed
    await sink.aclose()
    assert [e.event_id for e in read_audit_log(tmp_path / "outbox.jsonl").events] == [
        "e1",
        "e2",
        "e3",
    ]


async def test_a_run_through_a_full_outbox_stops_dispatching_when_fail_closed(
    tmp_path: Path,
) -> None:
    sink = AsyncOutboxAuditSink(JsonlAuditSink(tmp_path / "o.jsonl"), max_pending_bytes=6000)
    runtime = fail_closed(Runtime.development(registered=[bench_tool], audit=sink))
    with pytest.raises(AuditWriteFailed):
        async with runtime.run("run-1") as ctx:
            for index in range(20):
                await ctx.call("bench", "read", {"n": index}, effect_id=f"e{index}")
    assert 0 < len(TOOL_CALLS) < 20
    assert runtime.suspended_runs() == ("run-1",)
    await sink.aclose()


def an_operation() -> Operation:
    return Operation(OperationKind.TOOL_CALL, DEFAULT_PRINCIPAL, "bench", "read", "d", run_id="r")


def an_emitter(sink: Any, *, closed: bool, version: str = "v1") -> AuditEmitter:
    return AuditEmitter(
        sink=sink,
        clock=lambda: datetime(2026, 1, 1, tzinfo=UTC),
        fail_closed=closed,
        policy_version=version,
    )


@pytest.mark.parametrize("threaded", [False, True])
def test_every_sink_gets_the_awaited_hooks(threaded: bool) -> None:
    inner = RecordingInner()
    emitter = an_emitter(ThreadedAuditSink(inner) if threaded else inner, closed=True)
    assert emitter.execution_guard == emitter.aauthorization_guard
    assert emitter.consumption_hook == emitter.aapproval_consumed
    assert emitter.transition_hook == emitter.aeffect_transitioned


async def test_policy_changes_made_synchronously_are_recorded_before_authorizing() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    emitter = an_emitter(sink, closed=True, version="v0")
    emitter.set_policy_version("v1")
    emitter.set_policy_version("v2")
    assert inner.events == []
    assert await emitter.aauthorization_guard(an_operation()) is None
    assert [(e.event_type, e.policy_version) for e in inner.events] == [
        (AuditEventType.POLICY_CHANGED, "v1"),
        (AuditEventType.POLICY_CHANGED, "v2"),
        (AuditEventType.OPERATION_AUTHORIZED, "v2"),
    ]
    assert inner.events[0].attributes == {}
    assert inner.events[1].attributes == {"previous_policy_version": "v1"}
    assert inner.events[0].timestamp == datetime(2026, 1, 1, tzinfo=UTC)
    await sink.aclose()


async def test_queued_policy_changes_record_the_same_versions_for_either_sink() -> None:
    def versions(events: list[AuditEvent]) -> list[tuple[str | None, dict[str, str]]]:
        return [
            (e.policy_version, dict(e.attributes))
            for e in events
            if e.event_type is AuditEventType.POLICY_CHANGED
        ]

    sync_inner = RecordingInner()
    sync_emitter = an_emitter(sync_inner, closed=True, version="v0")
    async_inner = RecordingInner()
    sink = ThreadedAuditSink(async_inner)
    async_emitter = an_emitter(sink, closed=True, version="v0")
    for version in ("v1", "v2", "v3"):
        sync_emitter.set_policy_version(version)
        async_emitter.set_policy_version(version)
    assert await sync_emitter.aauthorization_guard(an_operation()) is None
    assert await async_emitter.aauthorization_guard(an_operation()) is None
    assert versions(async_inner.events) == versions(sync_inner.events)
    assert [v for v, _ in versions(async_inner.events)] == ["v1", "v2", "v3"]
    await sink.aclose()


@pytest.mark.parametrize("threaded", [False, True])
async def test_a_policy_change_after_the_last_event_is_recorded_when_the_emitter_closes(
    threaded: bool,
) -> None:
    inner = RecordingInner()
    emitter = an_emitter(ThreadedAuditSink(inner) if threaded else inner, closed=True)
    await emitter.aemit(AuditEventType.RUN_STARTED, "run-1")
    emitter.set_policy_version("v2")
    await emitter.aclose()
    changes = [
        e.policy_version for e in inner.events if e.event_type is AuditEventType.POLICY_CHANGED
    ]
    assert changes[-1] == "v2"


async def test_an_unrecorded_policy_change_blocks_authorization_until_it_is_recorded() -> None:
    inner = RecordingInner()
    inner.fail_on = {-1}
    sink = ThreadedAuditSink(inner)
    emitter = an_emitter(sink, closed=True, version="v0")
    emitter.set_policy_version("v1")
    assert await emitter.aauthorization_guard(an_operation()) == AUDIT_UNAVAILABLE
    assert inner.events == []
    inner.fail_on = set()
    assert await emitter.aauthorization_guard(an_operation()) is None
    assert [e.event_type for e in inner.events] == [
        AuditEventType.POLICY_CHANGED,
        AuditEventType.OPERATION_AUTHORIZED,
    ]
    await sink.aclose()


async def test_observers_still_see_each_event_after_its_write() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    seen: list[tuple[str, bool]] = []

    class Watcher:
        def observe(self, recorded: AuditEvent) -> None:
            seen.append((recorded.event_type.value, recorded in inner.events))

    runtime = Runtime.development(registered=[bench_tool], audit=sink, observers=[Watcher()])
    async with runtime.run("run-1") as ctx:
        await ctx.call("bench", "read", {"n": 1}, effect_id="e1")
    await sink.aclose()
    assert seen
    assert all(written for _, written in seen)
    assert [name for name, _ in seen] == [e.event_type.value for e in inner.events]


async def test_concurrent_calls_in_one_run_record_a_single_run_start() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    runtime = Runtime.development(registered=[bench_tool], audit=sink)
    async with runtime.run("run-1") as ctx:
        await asyncio.gather(
            *(ctx.call("bench", "read", {"n": i}, effect_id=f"e{i}") for i in range(6))
        )
    await sink.aclose()
    starts = [e for e in inner.events if e.event_type is AuditEventType.RUN_STARTED]
    assert len(starts) == 1
    assert inner.events[0] is starts[0]


async def test_the_event_order_inside_a_run_is_kept_with_many_runs_in_flight() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    runtime = Runtime.development(agents=[worker], registered=[bench_tool], audit=sink)

    async def one(index: int) -> None:
        async with runtime.run(f"run-{index}") as ctx:
            await worker(ctx, calls=3)

    await asyncio.gather(*(one(index) for index in range(20)))
    await sink.aclose()
    by_run: dict[str, list[AuditEvent]] = {}
    for recorded in inner.events:
        by_run.setdefault(recorded.run_id, []).append(recorded)
    assert len(by_run) == 20
    for events in by_run.values():
        assert events[0].event_type is AuditEventType.RUN_STARTED
        assert events[-1].event_type is AuditEventType.RUN_COMPLETED
        assert len({e.event_id for e in events}) == len(events)


async def test_recovery_records_its_transitions_through_an_async_sink() -> None:
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)
    runtime = Runtime.development(registered=[bench_tool], audit=sink)
    journal = services_of(runtime).journal
    meta = EffectMeta((OperationKind.TOOL_CALL, "bench", "read"), "digest", RecoveryMode.NONE)
    journal.begin("stale", meta)
    assert await services_of(runtime).effects.arecover() == {"stale": EffectState.ABANDONED}
    await sink.aclose()
    [recorded] = [e for e in inner.events if e.event_type is AuditEventType.EFFECT_TRANSITIONED]
    assert recorded.decision == "abandoned"


async def test_cancelling_the_caller_does_not_cancel_a_write_already_handed_over() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner)
    caller = asyncio.create_task(sink.append(event(1)))
    await until(inner.entered.is_set)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert inner.events == []
    inner.gate.set()
    await sink.aclose()
    assert [e.event_id for e in inner.events] == ["e1"]


async def test_close_drains_everything_already_queued_then_refuses_new_writes() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner)
    writers = [asyncio.create_task(sink.append(event(n))) for n in range(5)]
    await until(lambda: sink.pending == 5)
    closing = asyncio.create_task(sink.aclose())
    await until(lambda: sink.closed)
    with pytest.raises(AuditUnavailable, match="closed"):
        await sink.append(event(99))
    inner.gate.set()
    await asyncio.gather(*writers)
    await closing
    assert [e.event_id for e in inner.events] == [f"e{n}" for n in range(5)]
    assert inner.closed
    await sink.aclose()
    sink.close()


async def test_a_full_queue_makes_the_caller_wait_and_never_drops_an_event() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner, max_pending=2)
    writers = [asyncio.create_task(sink.append(event(n))) for n in range(6)]
    await until(lambda: sink.pending == 2)
    await run_ready_tasks()
    assert sink.pending == 2
    assert not any(w.done() for w in writers)
    inner.gate.set()
    await asyncio.gather(*writers)
    await sink.aclose()
    assert [e.event_id for e in inner.events] == [f"e{n}" for n in range(6)]


async def test_a_waiting_caller_that_is_cancelled_leaves_no_event_behind() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner, max_pending=1)
    first = asyncio.create_task(sink.append(event(1)))
    await until(inner.entered.is_set)
    second = asyncio.create_task(sink.append(event(2)))
    await run_ready_tasks()
    second.cancel()
    with pytest.raises(asyncio.CancelledError):
        await second
    inner.gate.set()
    await first
    await sink.aclose()
    assert [e.event_id for e in inner.events] == ["e1"]


async def test_a_write_timeout_fails_the_caller_but_the_write_still_lands() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner, write_timeout=0.5)
    with pytest.raises(AuditUnavailable, match="did not finish within 0.5s"):
        await sink.append(event(1))
    inner.gate.set()
    await sink.aclose()
    assert [e.event_id for e in inner.events] == ["e1"]


async def test_a_failing_write_is_reported_and_the_next_one_still_works() -> None:
    inner = RecordingInner()
    inner.fail_on = {1}
    sink = ThreadedAuditSink(inner)
    await sink.append(event(0))
    with pytest.raises(AuditUnavailable, match="disk full"):
        await sink.append(event(1))
    await sink.append(event(2))
    assert not sink.failed
    await sink.aclose()
    assert [e.event_id for e in inner.events] == ["e0", "e2"]


async def test_a_dead_writer_fails_every_waiting_write_and_all_later_ones() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    inner.die_on = {1}
    sink = ThreadedAuditSink(inner)
    writers = [asyncio.create_task(sink.append(event(n))) for n in (1, 2, 3)]
    await until(lambda: sink.pending == 3)
    inner.gate.set()
    outcomes = await asyncio.gather(*writers, return_exceptions=True)
    assert all(isinstance(o, AuditUnavailable) for o in outcomes)
    assert sink.failed
    assert sink.pending == 0
    with pytest.raises(AuditUnavailable, match="writer thread stopped"):
        await sink.append(event(4))
    assert inner.events == []
    await sink.aclose()


def test_the_sink_validates_its_options() -> None:
    inner = RecordingInner()
    with pytest.raises(ValueError, match="max_pending: must be at least 1"):
        ThreadedAuditSink(inner, max_pending=0)
    with pytest.raises(ValueError, match="write_timeout: must be positive"):
        ThreadedAuditSink(inner, write_timeout=0)


def test_close_works_without_a_running_loop_and_without_a_thread() -> None:
    inner = RecordingInner()
    with ThreadedAuditSink(inner) as sink:
        assert sink.inner is inner
        closed = [sink.closed]
    closed.append(sink.closed)
    assert closed == [False, True]
    assert inner.closed


async def test_an_async_guard_can_deny_dispatch() -> None:
    reasons: list[str | None] = [None]

    async def guard(operation: Operation) -> str | None:
        await asyncio.sleep(0)
        return reasons[0]

    runtime = Runtime.development(registered=[bench_tool])
    services_of(runtime).kernel.add_execution_guard(guard)
    async with runtime.run("run-1") as ctx:
        allowed = await ctx.call("bench", "read", {"n": 1}, effect_id="e1")
        reasons[0] = "blocked_async"
        denied = await ctx.call("bench", "read", {"n": 2}, effect_id="e2")
    assert allowed.state is EffectState.CONFIRMED
    assert denied.state is EffectState.FAILED
    assert TOOL_CALLS == [1]


async def test_an_async_consumption_hook_records_before_the_approved_call_runs() -> None:
    key = generate_private_key()
    order: list[str] = []
    verdicts: list[str | None] = [None]

    async def adapter(content: bytes, operation: Operation) -> bytes:
        order.append("adapter")
        return b"{}"

    async def hook(operation: Operation) -> str | None:
        await asyncio.sleep(0)
        order.append("hook")
        return verdicts[0]

    class Open(ApprovalLedger):
        def consume_for_execution(self, operation: Operation) -> None:
            order.append("consume")

    open_ledger = Open(
        verifier=Ed25519Verifier("reviewers", key.public_key()),
        clock=lambda: datetime(2026, 1, 1, tzinfo=UTC),
        policy_version="p1",
        requirements=ApprovalRequirements({}),
    )
    digest = digest_of_bytes(b"{}")
    call = Operation(OperationKind.TOOL_CALL, DEFAULT_PRINCIPAL, "bench", "read", digest)
    guarded = approved(adapter, open_ledger, call.route, hook)
    assert await guarded(b"{}", call) == b"{}"
    assert order == ["consume", "hook", "adapter"]
    verdicts[0] = "audit_unavailable"
    with pytest.raises(DeniedBeforeDispatch) as refusal:
        await guarded(b"{}", call)
    assert refusal.value.reason == "audit_unavailable"
    assert order.count("adapter") == 1


class CrashingStore(InMemoryRunStore):
    crash = True

    def save(self, record: RunRecord) -> None:
        if self.crash and record.effects:
            raise SystemExit("crash after the journal confirmed the effect")
        super().save(record)


async def test_a_journaled_backend_recovers_through_the_awaited_variant() -> None:
    async def pay_agent(ctx: Context) -> Any:
        return await ctx.tool(bench_tool, n=5, effect_id="c1")

    agents = AgentRegistry()
    agents.register("pay", pay_agent)
    journal = InMemoryJournal()
    store = CrashingStore()
    inner = RecordingInner()
    sink = ThreadedAuditSink(inner)

    def build() -> JournaledBackend:
        runtime = Runtime.local(
            registry=declared_registry([], []),
            verifiers=[],
            policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
            security=SecurityConfig.development(),
            adapters={},
            journal=journal,
            registered=[bench_tool],
            audit=sink,
        )
        return JournaledBackend(runtime, agents, journal=journal, store=store)

    with pytest.raises(SystemExit):
        await build().run(ExecutionRequest("run-1", "pay"))
    store.crash = False
    backend = build()
    assert await backend.arecover_interrupted() == ("run-1",)
    assert (await backend.resume("run-1")).status is ExecutionStatus.REVIEW_REQUIRED
    await sink.aclose()
    assert TOOL_CALLS == [5]
    assert AuditEventType.OPERATION_COMPLETED in {e.event_type for e in inner.events}
    assert await backend.arecover_interrupted() == ()


@FORKING
def test_a_forked_child_appends_through_a_new_writer_thread(tmp_path: Path) -> None:
    sink = AsyncJsonlAuditSink(tmp_path / "audit.jsonl")
    asyncio.run(sink.append(event(1)))

    def child() -> str:
        async def append() -> None:
            await asyncio.wait_for(sink.append(event(2)), 5)

        asyncio.run(append())
        return f"{sink.pending}"

    assert in_forked_child(child) == "0"
    asyncio.run(sink.append(event(3)))
    sink.close()
    assert [e.event_id for e in read_audit_log(sink.path).events] == ["e1", "e2", "e3"]


@FORKING
async def test_writes_pending_at_a_fork_are_written_once_by_the_parent_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(forking, "QUIESCE_SECONDS", 0.05)
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner, max_pending=2)
    first = asyncio.create_task(sink.append(event(1)))
    second = asyncio.create_task(sink.append(event(2)))
    await asyncio.to_thread(inner.entered.wait, 5)
    await until(lambda: sink.pending == 2)
    orphans = tuple(sink._pending)
    slots = orphans[0].slots

    def child() -> str:
        inner.gate.set()
        time.sleep(0.1)
        failures = sorted(str(orphan.future.exception()) for orphan in orphans)
        asyncio.run(asyncio.wait_for(sink.append(event(3)), 5))
        return json.dumps(
            {
                "failures": failures,
                "pending": sink.pending,
                "written": [e.event_id for e in inner.events],
                "slots_locked": slots.locked(),
            }
        )

    report = json.loads(in_forked_child(child))
    abandoned = (
        "ext/audit/asynchronous.py: append: queued before a fork "
        "and not written in the child process"
    )
    assert report == {
        "failures": [abandoned, abandoned],
        "pending": 0,
        "written": ["e3"],
        "slots_locked": False,
    }
    inner.gate.set()
    await first
    await second
    assert [e.event_id for e in inner.events] == ["e1", "e2"]
    sink.close()


@FORKING
async def test_a_fork_waits_for_the_write_in_flight() -> None:
    inner = RecordingInner()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner)
    pending = asyncio.create_task(sink.append(event(1)))
    await asyncio.to_thread(inner.entered.wait, 5)
    threading.Timer(0.2, inner.gate.set).start()

    def child() -> str:
        return f"{[e.event_id for e in inner.events]}:{sink.pending}"

    assert in_forked_child(child) == "['e1']:0"
    await pending
    sink.close()


@FORKING
def test_a_forked_child_opens_its_own_sqlite_connection(tmp_path: Path) -> None:
    sink = AsyncSqliteAuditSink(tmp_path / "audit.db")
    asyncio.run(sink.append(event(1)))
    inherited = sink.inner
    assert isinstance(inherited, SqliteAuditSink)
    parent_connection = inherited._connection

    def child() -> str:
        from tystio.agent.ext.forked_connections import parked

        asyncio.run(asyncio.wait_for(sink.append(event(2)), 5))
        kept = any(c is parent_connection for c in parked())
        return f"{sink.inner is inherited}:{kept}"

    assert in_forked_child(child) == "False:True"
    assert sink.inner is inherited
    asyncio.run(sink.append(event(3)))
    assert [e.event_id for e in sink.events_for_run("run")] == ["e1", "e2", "e3"]
    sink.close()


@FORKING
def test_a_child_that_cannot_reopen_sqlite_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink = AsyncSqliteAuditSink(tmp_path / "audit.db")
    asyncio.run(sink.append(event(1)))

    def child() -> str:
        try:
            asyncio.run(sink.append(event(2)))
        except AuditUnavailable as error:
            return f"{sink.failed}:{error}"
        return "appended"

    def refuse(path: Path) -> None:
        raise AuditUnavailable("cannot reopen")

    monkeypatch.setattr("tystio.agent.ext.audit.asynchronous.SqliteAuditSink", refuse)
    report = in_forked_child(child)
    assert report.startswith("True:ext/audit/asynchronous.py: append: the writer thread stopped")
    assert "cannot reopen" in report
    asyncio.run(sink.append(event(3)))
    assert [e.event_id for e in sink.events_for_run("run")] == ["e1", "e3"]
    sink.close()


@FORKING
def test_forked_children_append_through_the_outbox_sink(tmp_path: Path) -> None:
    sink = AsyncOutboxAuditSink(JsonlAuditSink(tmp_path / "outbox.jsonl"), max_pending_bytes=10**6)
    asyncio.run(sink.append(event(1)))

    def child() -> str:
        asyncio.run(asyncio.wait_for(sink.append(event(2)), 5))
        return "ok"

    assert in_forked_child(child) == "ok"
    assert [e.event_id for e in read_audit_log(sink.path).events] == ["e1", "e2"]
    sink.close()


async def test_a_second_close_after_a_timed_out_one_closes_the_inner_sink() -> None:
    import time as clock

    from tystio.agent.kernel.audit import AuditEvent, AuditEventType

    class Slow:
        closed = 0

        def append(self, event: AuditEvent) -> None:
            clock.sleep(0.3)

        def close(self) -> None:
            Slow.closed += 1

    sink = ThreadedAuditSink(Slow())
    event = AuditEvent("e", datetime.now(UTC), AuditEventType.RUN_STARTED, "r")
    pending = asyncio.create_task(sink.append(event))
    await asyncio.sleep(0.05)
    sink.close(timeout=0.05)
    assert Slow.closed == 0
    await pending
    sink.close()
    sink.close()
    assert Slow.closed == 1


class HoldingPolicyChange:
    def __init__(self) -> None:
        self.events: list[tuple[AuditEventType, str | None]] = []
        self.hold = threading.Event()
        self.entered = threading.Event()
        self.lock = threading.Lock()

    def record(self, event: AuditEvent) -> None:
        with self.lock:
            self.events.append((event.event_type, event.policy_version))


class SyncHoldingPolicyChange(HoldingPolicyChange):
    def append(self, event: AuditEvent) -> None:
        if event.event_type is AuditEventType.POLICY_CHANGED:
            self.entered.set()
            self.hold.wait(5)
        self.record(event)


class AsyncHoldingPolicyChange(HoldingPolicyChange):
    async def append(self, event: AuditEvent) -> None:
        if event.event_type is AuditEventType.POLICY_CHANGED:
            self.entered.set()
            await asyncio.to_thread(self.hold.wait, 5)
        self.record(event)


@pytest.mark.parametrize("sink_kind", [SyncHoldingPolicyChange, AsyncHoldingPolicyChange])
def test_an_event_on_another_loop_waits_for_the_policy_change_being_written(
    sink_kind: type[HoldingPolicyChange],
) -> None:
    inner = sink_kind()
    emitter = an_emitter(inner, closed=True, version="v0")
    emitter.set_policy_version("v1")

    def authorize() -> None:
        asyncio.run(emitter.aauthorization_guard(an_operation()))

    writing = threading.Thread(target=authorize)
    writing.start()
    assert inner.entered.wait(5)
    waiting = threading.Thread(target=authorize)
    waiting.start()
    waiting.join(0.2)
    assert waiting.is_alive()
    inner.hold.set()
    writing.join(5)
    waiting.join(5)
    assert inner.events == [
        (AuditEventType.POLICY_CHANGED, "v1"),
        (AuditEventType.OPERATION_AUTHORIZED, "v1"),
        (AuditEventType.OPERATION_AUTHORIZED, "v1"),
    ]
