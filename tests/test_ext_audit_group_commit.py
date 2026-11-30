import asyncio
import json
import multiprocessing
import os
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from audit_batch_support import numbered, write_from_a_process
from forking_support import in_forked_child
from motif.agent.core.audit import AuditEvent, AuditUnavailable
from motif.agent.ext.audit_async import (
    AsyncJsonlAuditSink,
    AsyncOutboxAuditSink,
    AsyncSqliteAuditSink,
    ThreadedAuditSink,
)
from motif.agent.ext.audit_jsonl import JsonlAuditSink, read_audit_log
from motif.agent.ext.audit_outbox import OutboxAuditSink
from motif.agent.ext.audit_sqlite import SqliteAuditSink

FORKING = pytest.mark.filterwarnings("ignore::DeprecationWarning")


class Die(BaseException): ...


class OneAtATime:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self.calls: list[int] = []
        self.gate = threading.Event()
        self.gate.set()
        self.entered = threading.Event()
        self.fail_on: set[str] = set()

    def append(self, event: AuditEvent) -> None:
        self.entered.set()
        self.gate.wait(5)
        if event.event_id in self.fail_on:
            raise AuditUnavailable("disk full")
        self.calls.append(1)
        self.events.append(event)


class Batching(OneAtATime):
    def __init__(self) -> None:
        super().__init__()
        self.keep_before_failing = 0
        self.die_in_batch = False

    def append_many(self, events: Sequence[AuditEvent]) -> None:
        if self.die_in_batch:
            raise Die()
        if self.fail_on & {event.event_id for event in events}:
            self.events.extend(events[: self.keep_before_failing])
            raise AuditUnavailable("disk full")
        self.calls.append(len(events))
        self.events.extend(events)


async def settle(done: Callable[[], bool]) -> None:
    for _ in range(2000):
        if done():
            return
        await asyncio.sleep(0.001)
    raise AssertionError("condition was not reached")


async def queued_behind_one(
    sink: ThreadedAuditSink, inner: OneAtATime, count: int
) -> list["asyncio.Task[None]"]:
    inner.gate.clear()
    tasks = [asyncio.create_task(sink.append(numbered(0)))]
    await asyncio.to_thread(inner.entered.wait, 5)
    tasks += [asyncio.create_task(sink.append(numbered(n))) for n in range(1, count)]
    await settle(lambda: sink.pending == count)
    inner.gate.set()
    return tasks


async def test_writes_waiting_together_reach_the_inner_sink_as_one_batch_in_order() -> None:
    inner = Batching()
    sink = ThreadedAuditSink(inner)
    await asyncio.gather(*await queued_behind_one(sink, inner, 50))
    sink.close()
    assert inner.calls == [1, 49]
    assert len(inner.calls) < len(inner.events)
    assert [e.event_id for e in inner.events] == [f"e{n}" for n in range(50)]


async def test_a_batch_never_exceeds_max_batch() -> None:
    inner = Batching()
    sink = ThreadedAuditSink(inner, max_batch=8)
    await asyncio.gather(*await queued_behind_one(sink, inner, 41))
    sink.close()
    assert sink.max_batch == 8
    assert inner.calls == [1, 8, 8, 8, 8, 8]
    assert [e.event_id for e in inner.events] == [f"e{n}" for n in range(41)]


async def test_max_batch_one_writes_every_event_alone() -> None:
    inner = Batching()
    sink = ThreadedAuditSink(inner, max_batch=1)
    await asyncio.gather(*await queued_behind_one(sink, inner, 6))
    sink.close()
    assert inner.calls == [1] * 6


async def test_a_failed_batch_fails_every_caller_in_it_and_the_sink_stays_usable() -> None:
    inner = Batching()
    inner.fail_on = {"e7"}
    sink = ThreadedAuditSink(inner)
    tasks = await queued_behind_one(sink, inner, 10)
    outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    assert outcomes[0] is None
    assert all(isinstance(outcome, AuditUnavailable) for outcome in outcomes[1:])
    assert len({id(outcome) for outcome in outcomes[1:]}) == 9
    assert "e3: a batch of 9 events was not recorded as a whole: disk full" in str(outcomes[3])
    assert [e.event_id for e in inner.events] == ["e0"]
    assert not sink.failed
    await sink.append(numbered(99))
    sink.close()
    assert [e.event_id for e in inner.events] == ["e0", "e99"]


async def test_a_partly_written_batch_still_fails_every_caller() -> None:
    inner = Batching()
    inner.fail_on = {"e4"}
    inner.keep_before_failing = 3
    sink = ThreadedAuditSink(inner)
    outcomes = await asyncio.gather(
        *await queued_behind_one(sink, inner, 6), return_exceptions=True
    )
    sink.close()
    assert [type(outcome) for outcome in outcomes[1:]] == [AuditUnavailable] * 5
    assert [e.event_id for e in inner.events] == ["e0", "e1", "e2", "e3"]


async def test_an_inner_sink_without_batches_is_written_one_event_at_a_time() -> None:
    inner = OneAtATime()
    inner.fail_on = {"e3"}
    sink = ThreadedAuditSink(inner)
    outcomes = await asyncio.gather(
        *await queued_behind_one(sink, inner, 6), return_exceptions=True
    )
    sink.close()
    assert [type(outcome) for outcome in outcomes] == [
        type(None),
        type(None),
        type(None),
        AuditUnavailable,
        type(None),
        type(None),
    ]
    assert str(outcomes[3]) == "disk full"
    assert inner.calls == [1] * 5
    assert [e.event_id for e in inner.events] == ["e0", "e1", "e2", "e4", "e5"]


async def test_a_writer_that_dies_in_a_batch_fails_every_pending_caller() -> None:
    inner = Batching()
    inner.die_in_batch = True
    sink = ThreadedAuditSink(inner)
    outcomes = await asyncio.gather(
        *await queued_behind_one(sink, inner, 5), return_exceptions=True
    )
    assert outcomes[0] is None
    assert [type(outcome) for outcome in outcomes[1:]] == [AuditUnavailable] * 4
    assert sink.failed
    with pytest.raises(AuditUnavailable, match="the writer thread stopped"):
        await sink.append(numbered(9))


async def test_max_delay_collects_writes_that_arrive_a_little_later() -> None:
    inner = Batching()
    sink = ThreadedAuditSink(inner, max_delay=0.5, max_batch=5)

    async def late(number: int) -> None:
        await asyncio.sleep(0.005 * number)
        await sink.append(numbered(number))

    started = time.perf_counter()
    await asyncio.gather(*(late(n) for n in range(5)))
    elapsed = time.perf_counter() - started
    sink.close()
    assert sink.max_delay == 0.5
    assert inner.calls == [5]
    assert elapsed < 0.5


async def test_close_does_not_wait_for_max_delay() -> None:
    inner = Batching()
    sink = ThreadedAuditSink(inner, max_delay=30.0)
    pending = asyncio.create_task(sink.append(numbered(1)))
    await settle(lambda: sink.pending == 1)
    started = time.perf_counter()
    await sink.aclose()
    await pending
    assert time.perf_counter() - started < 10
    assert [e.event_id for e in inner.events] == ["e1"]


def test_batch_options_are_validated() -> None:
    with pytest.raises(ValueError, match="ext/audit_async.py: max_batch: must be at least 1"):
        ThreadedAuditSink(Batching(), max_batch=0)
    with pytest.raises(ValueError, match="ext/audit_async.py: max_delay: must not be negative"):
        ThreadedAuditSink(Batching(), max_delay=-1.0)


class SlowJsonl(JsonlAuditSink):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.calls = 0

    def append(self, event: AuditEvent) -> None:
        self.calls += 1
        time.sleep(0.002)
        super().append(event)

    def append_many(self, events: Sequence[AuditEvent]) -> None:
        self.calls += 1
        time.sleep(0.002)
        super().append_many(events)


async def test_concurrent_appends_form_batches_without_any_gate(tmp_path: Path) -> None:
    inner = SlowJsonl(tmp_path / "audit.jsonl")
    sink = ThreadedAuditSink(inner)

    async def series(worker: int) -> None:
        for n in range(5):
            await sink.append(numbered(n, f"w{worker}-"))

    await asyncio.gather(*(series(worker) for worker in range(40)))
    sink.close()
    read = read_audit_log(inner.path)
    assert inner.calls < 200
    assert len(read.events) == 200
    assert not read.torn_tail and not read.invalid_lines
    for worker in range(40):
        own = [e.event_id for e in read.events if e.event_id.startswith(f"w{worker}-")]
        assert own == [f"w{worker}-{n}" for n in range(5)]


def count_fsyncs(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seen: list[int] = []
    real = os.fsync

    def counting(descriptor: int) -> None:
        seen.append(descriptor)
        real(descriptor)

    monkeypatch.setattr(os, "fsync", counting)
    return seen


def test_jsonl_append_many_syncs_once_and_keeps_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink = JsonlAuditSink(tmp_path / "audit.jsonl")
    sink.append(numbered(0))
    fsyncs = count_fsyncs(monkeypatch)
    sink.append(numbered(1))
    for_one = len(fsyncs)
    del fsyncs[:]
    sink.append_many([numbered(n) for n in range(2, 30)])
    assert len(fsyncs) == for_one == 1
    sink.append_many([])
    assert len(fsyncs) == 1
    read = read_audit_log(sink.path)
    assert [e.event_id for e in read.events] == [f"e{n}" for n in range(30)]
    assert sink.path.read_bytes().count(b"\n") == 30


def test_jsonl_append_many_starts_on_a_new_line_after_a_torn_tail(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(numbered(0))
    with path.open("ab") as handle:
        handle.write(b'{"torn')
    sink.append_many([numbered(1), numbered(2)])
    read = read_audit_log(path)
    assert [e.event_id for e in read.events] == ["e0", "e1", "e2"]
    assert read.invalid_lines == (2,)


def test_jsonl_append_many_reports_a_failed_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink = JsonlAuditSink(tmp_path / "audit.jsonl")

    def failing(descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", failing)
    with pytest.raises(AuditUnavailable, match="ext/audit_jsonl.py: append_many: .*No space"):
        sink.append_many([numbered(1), numbered(2)])


def test_jsonl_append_many_refuses_an_exposed_file(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(numbered(0))
    path.chmod(0o644)
    with pytest.raises(AuditUnavailable, match="append_many: .*open to group or others"):
        sink.append_many([numbered(1), numbered(2)])
    assert path.read_bytes().count(b"\n") == 1


def test_sqlite_append_many_commits_once_and_is_all_or_nothing(tmp_path: Path) -> None:
    with SqliteAuditSink(tmp_path / "audit.db") as sink:
        statements: list[str] = []
        connection = sink._open("test")
        connection.set_trace_callback(statements.append)
        sink.append_many([numbered(n) for n in range(20)])
        connection.set_trace_callback(None)
        assert [s for s in statements if s in ("BEGIN IMMEDIATE", "COMMIT")] == [
            "BEGIN IMMEDIATE",
            "COMMIT",
        ]
        assert [e.event_id for e in sink.events_for_run("run")] == [f"e{n}" for n in range(20)]
        with pytest.raises(AuditUnavailable, match="append_many: .*none of 3 events recorded"):
            sink.append_many([numbered(30), numbered(5), numbered(31)])
        assert len(sink.events_for_run("run")) == 20
        sink.append_many([])
        sink.append(numbered(40))
        assert len(sink.events_for_run("run")) == 21
    with pytest.raises(AuditUnavailable, match="append_many: .*sink is closed"):
        sink.append_many([numbered(50)])


def test_sqlite_append_many_is_durable_across_connections(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    with SqliteAuditSink(path) as sink:
        sink.append_many([numbered(n) for n in range(5)])
        other = sqlite3.connect(path)
        try:
            assert other.execute("SELECT COUNT(*) FROM audit_events").fetchone() == (5,)
        finally:
            other.close()


class SingleLog:
    def __init__(self, path: Path) -> None:
        self._log = JsonlAuditSink(path)

    @property
    def path(self) -> Path:
        return self._log.path

    def append(self, event: AuditEvent) -> None:
        self._log.append(event)


def test_the_outbox_batches_only_when_its_log_does(tmp_path: Path) -> None:
    batching = OutboxAuditSink(JsonlAuditSink(tmp_path / "a.jsonl"), max_pending_bytes=1 << 20)
    batching.append_many([numbered(n) for n in range(4)])
    assert len(read_audit_log(batching.path).events) == 4
    single = OutboxAuditSink(SingleLog(tmp_path / "b.jsonl"), max_pending_bytes=1 << 20)
    assert getattr(single, "append_many", None) is None
    with pytest.raises(AttributeError, match="ext/audit_outbox.py: append_many"):
        single.append_many([numbered(1)])


def test_the_outbox_refuses_a_batch_that_would_pass_the_limit_and_writes_none(
    tmp_path: Path,
) -> None:
    path = tmp_path / "outbox.jsonl"
    probe = JsonlAuditSink(tmp_path / "probe.jsonl")
    probe.append(numbered(0))
    line = probe.path.stat().st_size
    sink = OutboxAuditSink(JsonlAuditSink(path), max_pending_bytes=2 * line)
    with pytest.raises(AuditUnavailable, match="before event 3 of 4; none of them was recorded"):
        sink.append_many([numbered(n) for n in range(4)])
    assert not path.exists()
    sink.append_many([numbered(0), numbered(1)])
    assert sink.pending_bytes() == 2 * line
    with pytest.raises(AuditUnavailable, match="before event 1 of 1"):
        sink.append_many([numbered(2)])
    with pytest.raises(AuditUnavailable, match="reach the limit"):
        sink.append(numbered(2))
    assert len(read_audit_log(path).events) == 2


async def test_the_async_outbox_and_sqlite_sinks_batch(tmp_path: Path) -> None:
    outbox = AsyncOutboxAuditSink(JsonlAuditSink(tmp_path / "o.jsonl"), max_pending_bytes=1 << 20)
    store = AsyncSqliteAuditSink(tmp_path / "audit.db", max_batch=4)
    assert outbox.max_batch == 256 and store.max_batch == 4
    await asyncio.gather(*(outbox.append(numbered(n)) for n in range(30)))
    await asyncio.gather(*(store.append(numbered(n)) for n in range(30)))
    assert [e.event_id for e in store.events_for_run("run")] == [f"e{n}" for n in range(30)]
    await outbox.aclose()
    await store.aclose()
    assert [e.event_id for e in read_audit_log(tmp_path / "o.jsonl").events] == [
        f"e{n}" for n in range(30)
    ]


def test_four_spawned_processes_batch_into_one_file_without_damage(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    context = multiprocessing.get_context("spawn")
    workers = [
        context.Process(target=write_from_a_process, args=(str(path), worker, 150))
        for worker in range(4)
    ]
    for process in workers:
        process.start()
    for process in workers:
        process.join(60)
    assert [process.exitcode for process in workers] == [0, 0, 0, 0]
    raw = path.read_bytes()
    assert raw.endswith(b"\n")
    read = read_audit_log(path)
    assert not read.torn_tail and not read.invalid_lines
    ids = Counter(e.event_id for e in read.events)
    assert len(ids) == 600 and set(ids.values()) == {1}
    assert ids.keys() == {f"w{worker}-{n}" for worker in range(4) for n in range(150)}
    for worker in range(4):
        own = [int(e.attributes["n"]) for e in read.events if e.event_id.startswith(f"w{worker}-")]
        assert own == sorted(own)


@FORKING
def test_a_forked_child_batches_through_its_own_writer(tmp_path: Path) -> None:
    sink = AsyncJsonlAuditSink(tmp_path / "audit.jsonl")

    async def burst(prefix: str) -> None:
        await asyncio.gather(*(sink.append(numbered(n, prefix)) for n in range(20)))

    asyncio.run(burst("p"))

    def child() -> str:
        asyncio.run(asyncio.wait_for(burst("c"), 10))
        return f"{sink.pending}"

    assert in_forked_child(child) == "0"
    asyncio.run(burst("q"))
    sink.close()
    events = [e.event_id for e in read_audit_log(sink.path).events]
    assert events == [f"{prefix}{n}" for prefix in "pcq" for n in range(20)]


@FORKING
async def test_a_batch_waiting_at_a_fork_is_written_once_by_the_parent_only() -> None:
    inner = Batching()
    sink = ThreadedAuditSink(inner)
    inner.gate.clear()
    tasks = [asyncio.create_task(sink.append(numbered(0)))]
    await asyncio.to_thread(inner.entered.wait, 5)
    tasks += [asyncio.create_task(sink.append(numbered(n))) for n in range(1, 6)]
    await settle(lambda: sink.pending == 6)
    threading.Timer(0.2, inner.gate.set).start()

    def child() -> str:
        time.sleep(0.1)
        return json.dumps([[e.event_id for e in inner.events], sink.pending])

    seen, pending = json.loads(in_forked_child(child))
    assert pending == 0
    assert seen in (["e0"], [f"e{n}" for n in range(6)])
    await asyncio.gather(*tasks)
    sink.close()
    assert inner.calls == [1, 5]
    assert [e.event_id for e in inner.events] == [f"e{n}" for n in range(6)]


async def test_a_write_that_timed_out_while_queued_is_not_recorded_later() -> None:
    inner = OneAtATime()
    inner.gate.clear()
    sink = ThreadedAuditSink(inner, write_timeout=0.05, max_batch=1)
    events = [numbered(0), numbered(1)]
    first = asyncio.ensure_future(sink.append(events[0]))
    await settle(inner.entered.is_set)
    with pytest.raises(AuditUnavailable, match="did not finish"):
        await sink.append(events[1])
    inner.gate.set()
    await asyncio.gather(first, return_exceptions=True)
    await settle(lambda: sink.pending == 0)
    assert [event.event_id for event in inner.events] == [events[0].event_id]
    sink.close()
