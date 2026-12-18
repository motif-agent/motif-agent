import asyncio
import json
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from forking_support import FORKING, in_forked_child
from motif.agent._internal.runtime.effects.managed import ManagedEffect
from motif.agent._internal.runtime.mediation import Kernel
from motif.agent._internal.runtime.runs.offload import (
    SerialThread,
    WorkAbandoned,
    serial_thread_for,
)
from motif.agent._internal.runtime.runs.run_identity import ExternalRunId, OpenRuns, RunSequence
from motif.agent.ext.storage.anchor import FileHeadAnchor
from motif.agent.ext.storage.chainlog import AnchorStatus
from motif.agent.ext.storage.errors import (
    JournalClosed,
    JournalCorrupt,
    JournalLocked,
    TailTruncated,
)
from motif.agent.ext.storage.journal import FileEffectJournal
from motif.agent.ext.storage.ledger import FileRecordingLedger
from motif.agent.kernel.digest import canonical_json, digest_of_bytes, snapshot_of
from motif.agent.kernel.effects.errors import (
    EffectAlreadyRecorded,
    IllegalTransition,
    JournalUnavailable,
)
from motif.agent.kernel.effects.state import EffectState, RecoveryMode
from motif.agent.kernel.operation import Operation, OperationKind
from motif.agent.ports.journal import EffectMeta, JournalWrite
from motif.agent.sdk.execution.development import VirtualClock
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from waiting import run_ready_tasks

ROUTE = (OperationKind.TOOL_CALL, "mail", "send")
META = EffectMeta(ROUTE, "0" * 64, RecoveryMode.NONE)
START = datetime(2026, 1, 1, tzinfo=UTC)
SEQUENCE = RunSequence()
PAYLOAD = {"to": "a"}
KEY = b"k" * 32
FULL = (
    EffectState.INTENT_RECORDED,
    EffectState.AUTHORIZED,
    EffectState.DISPATCHED,
    EffectState.CONFIRMED,
)


@dataclass(frozen=True)
class Entry:
    name: str


def begin(effect_id: str) -> JournalWrite:
    return JournalWrite(effect_id, EffectState.INTENT_RECORDED, META)


def step(effect_id: str, state: EffectState) -> JournalWrite:
    return JournalWrite(effect_id, state)


def records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def count_fsyncs(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seen: list[int] = []
    real = os.fsync

    def counting(descriptor: int) -> None:
        seen.append(descriptor)
        real(descriptor)

    monkeypatch.setattr(os, "fsync", counting)
    return seen


def test_a_batch_is_one_chained_record_synced_once_and_replayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    journal.begin("solo", META)
    fsyncs = count_fsyncs(monkeypatch)
    journal.begin("single", META)
    for_one = len(fsyncs)
    del fsyncs[:]
    outcomes = journal.write_many(
        [begin("a"), begin("b"), step("a", EffectState.AUTHORIZED), begin("c")]
    )
    assert outcomes == [None, None, None, None]
    assert len(fsyncs) == for_one == 1
    lines = records(path)
    assert [line["seq"] for line in lines] == [0, 1, 2]
    assert lines[2]["kind"] == "batch"
    assert [(e["kind"], e["effect_id"]) for e in lines[2]["entries"]] == [
        ("begin", "a"),
        ("begin", "b"),
        ("append", "a"),
        ("begin", "c"),
    ]
    assert lines[2]["prev"] == lines[1]["hash"]
    assert journal.history("a") == (EffectState.INTENT_RECORDED, EffectState.AUTHORIZED)
    journal.append("b", EffectState.AUTHORIZED)
    journal.close()
    reopened = FileEffectJournal(path)
    assert reopened.history("a") == (EffectState.INTENT_RECORDED, EffectState.AUTHORIZED)
    assert reopened.history("b") == (EffectState.INTENT_RECORDED, EffectState.AUTHORIZED)
    assert reopened.meta_of("c") == META
    assert set(reopened.unfinished()) == {"solo", "single", "a", "b", "c"}
    reopened.begin("d", META)
    reopened.close()
    assert [line["seq"] for line in records(path)] == [0, 1, 2, 3, 4]


def test_only_the_refused_writes_of_a_batch_fail(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    journal.begin("old", META)
    outcomes = journal.write_many(
        [
            begin("same"),
            begin("same"),
            begin("old"),
            step("same", EffectState.DISPATCHED),
            step("missing", EffectState.AUTHORIZED),
            step("old", EffectState.AUTHORIZED),
            step("old", EffectState.DISPATCHED),
            step("old", EffectState.AUTHORIZED),
        ]
    )
    assert [type(outcome) for outcome in outcomes] == [
        type(None),
        EffectAlreadyRecorded,
        EffectAlreadyRecorded,
        IllegalTransition,
        KeyError,
        type(None),
        type(None),
        IllegalTransition,
    ]
    assert str(outcomes[1]) == "adapters/journal/memory.py: effect: 'same' already has a record"
    assert str(outcomes[2]) == "adapters/journal/memory.py: effect: 'old' already has a record"
    assert "'same' cannot go from intent_recorded to dispatched" in str(outcomes[3])
    assert "'old' cannot go from dispatched to authorized" in str(outcomes[7])
    assert journal.history("same") == (EffectState.INTENT_RECORDED,)
    assert journal.history("old") == FULL[:3]
    assert journal.state_of("missing") is None
    journal.close()
    assert [len(line.get("entries", [1])) for line in records(path)] == [1, 3]
    reopened = FileEffectJournal(path)
    assert reopened.history("old") == FULL[:3]
    reopened.close()


def test_one_accepted_write_uses_the_single_record_format_and_none_writes_nothing(
    tmp_path: Path,
) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    assert journal.write_many([begin("a"), begin("a")])[0] is None
    assert journal.write_many([begin("a"), step("b", EffectState.AUTHORIZED)]) != [None, None]
    assert journal.write_many([]) == []
    journal.close()
    assert [(line["kind"], line["effect_id"]) for line in records(path)] == [("begin", "a")]


def test_max_batch_one_keeps_the_single_record_format(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path, max_batch=1)
    assert journal.max_batch == 1
    assert journal.write_many([begin("a"), begin("b"), begin("c")]) == [None, None, None]
    journal.close()
    assert [line["kind"] for line in records(path)] == ["begin", "begin", "begin"]
    for refused in (0, True, 2.0):
        with pytest.raises(ValueError, match=r"journal.py: max_batch: must be at least 1$"):
            FileEffectJournal(path, max_batch=refused)  # type: ignore[arg-type]


def test_a_larger_request_is_split_at_max_batch(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path, max_batch=3)
    assert journal.write_many([begin(f"e{n}") for n in range(7)]) == [None] * 7
    journal.close()
    assert [len(line.get("entries", [1])) for line in records(path)] == [3, 3, 1]
    assert len(FileEffectJournal(path).unfinished()) == 7


def test_an_io_failure_fails_the_whole_batch_and_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    journal.begin("old", META)
    real = os.fsync

    def failing(descriptor: int) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fsync", failing)
    with pytest.raises(OSError, match="Input/output error"):
        journal.write_many([begin("a"), begin("a"), step("old", EffectState.AUTHORIZED)])
    monkeypatch.setattr(os, "fsync", real)
    assert journal.state_of("a") is None
    assert journal.history("old") == (EffectState.INTENT_RECORDED,)
    assert journal.write_many([begin("a"), begin("b")]) == [None, None]
    journal.close()
    lines = records(path)
    assert [line["seq"] for line in lines] == [0, 1]
    assert [e["effect_id"] for e in lines[1]["entries"]] == ["a", "b"]
    reopened = FileEffectJournal(path)
    assert reopened.history("old") == (EffectState.INTENT_RECORDED,)
    reopened.close()


def test_a_torn_batch_is_dropped_whole_on_reopen(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    journal.begin("old", META)
    journal.write_many([begin("a"), begin("b"), begin("c")])
    journal.close()
    whole = path.read_bytes()
    path.write_bytes(whole[:-20])
    reopened = FileEffectJournal(path)
    assert reopened.recovered_partial_tail
    assert reopened.unfinished() == ("old",)
    reopened.begin("a", META)
    reopened.close()
    assert [line["seq"] for line in records(path)] == [0, 1]


class CountingAnchor(FileHeadAnchor):
    def __init__(self, path: Path) -> None:
        super().__init__(path, KEY)
        self.recorded: list[int] = []
        self.fail = False

    def record(self, sequence: int, head_hash: str) -> None:
        if self.fail:
            raise OSError(5, "anchor store is unreachable")
        super().record(sequence, head_hash)
        self.recorded.append(sequence)


def test_the_anchor_advances_once_per_batch_and_still_detects_truncation(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    anchor = CountingAnchor(tmp_path / "anchor.json")
    journal = FileEffectJournal(path, anchor, require_anchor=True)
    del anchor.recorded[:]
    journal.begin("old", META)
    journal.write_many([begin(f"e{n}") for n in range(10)])
    journal.write_many([step(f"e{n}", EffectState.AUTHORIZED) for n in range(10)])
    assert anchor.recorded == [1, 2, 3]
    journal.close()
    lines = records(path)
    assert all("auth" in line for line in lines)
    verified = FileEffectJournal(path, FileHeadAnchor(tmp_path / "anchor.json", KEY))
    assert verified.anchor_status is AnchorStatus.VERIFIED
    assert verified.history("e9") == (EffectState.INTENT_RECORDED, EffectState.AUTHORIZED)
    verified.close()
    whole = path.read_bytes()
    path.write_bytes(whole[: whole.rstrip(b"\n").rindex(b"\n") + 1])
    with pytest.raises(TailTruncated, match="2 records found but the anchor vouches for 3"):
        FileEffectJournal(path, FileHeadAnchor(tmp_path / "anchor.json", KEY))


def test_a_batch_written_before_a_failed_anchor_update_is_one_record_ahead(
    tmp_path: Path,
) -> None:
    path = tmp_path / "journal.log"
    anchor = CountingAnchor(tmp_path / "anchor.json")
    journal = FileEffectJournal(path, anchor)
    journal.begin("old", META)
    anchor.fail = True
    with pytest.raises(OSError, match="anchor store is unreachable"):
        journal.write_many([begin(f"e{n}") for n in range(10)])
    with pytest.raises(JournalClosed):
        journal.write_many([begin("later")])
    reopened = FileEffectJournal(path, FileHeadAnchor(tmp_path / "anchor.json", KEY))
    assert reopened.anchor_status is AnchorStatus.CAUGHT_UP
    assert len(reopened.unfinished()) == 11
    reopened.close()


def rewrite_last(path: Path, change: Any) -> None:
    lines = path.read_text().splitlines()
    record = json.loads(lines[-1])
    change(record)
    body = {name: value for name, value in record.items() if name != "hash"}
    record["hash"] = digest_of_bytes(canonical_json(body).encode("utf-8"))
    path.write_text("\n".join([*lines[:-1], canonical_json(record)]) + "\n")


def test_a_tampered_or_malformed_batch_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"

    def fresh() -> None:
        path.unlink(missing_ok=True)
        journal = FileEffectJournal(path)
        journal.write_many([begin("a"), begin("b")])
        journal.close()

    fresh()
    text = path.read_text()
    path.write_text(text.replace('"effect_id":"b"', '"effect_id":"x"'))
    with pytest.raises(JournalCorrupt, match="record hash does not match its content"):
        FileEffectJournal(path)
    fresh()
    rewrite_last(path, lambda record: record["entries"].pop())
    with pytest.raises(JournalCorrupt, match="batch: must carry at least two entries"):
        FileEffectJournal(path)
    fresh()
    rewrite_last(path, lambda record: record["entries"][0].update(extra=1))
    with pytest.raises(JournalCorrupt, match="batch: entry has unexpected fields"):
        FileEffectJournal(path)
    fresh()
    rewrite_last(path, lambda record: record["entries"].append(dict(record["entries"][0])))
    with pytest.raises(JournalCorrupt, match="'a' already has a record"):
        FileEffectJournal(path)
    fresh()
    rewrite_last(path, lambda record: record.update(effect_id="a"))
    with pytest.raises(JournalCorrupt, match="record has unexpected fields"):
        FileEffectJournal(path)


def operation(run_key: str, effect_id: str) -> Operation:
    return Operation(
        kind=ROUTE[0],
        principal=DEFAULT_PRINCIPAL,
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=snapshot_of(PAYLOAD).digest,
        run_id=run_key,
        operation_id=f"op-{effect_id}",
    )


def managed(journal: Any, adapter: Any) -> tuple[ManagedEffect, str]:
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
    return ManagedEffect(kernel, journal, {}), issued.key


class CountingJournal(FileEffectJournal):
    def __init__(self, path: Path, **options: Any) -> None:
        super().__init__(path, **options)
        self.batches: list[int] = []
        self.singles = 0
        self.fail: Exception | None = None

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]:
        self.batches.append(len(writes))
        if self.fail is not None:
            raise self.fail
        return super().write_many(writes)

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        self.singles += 1
        super().begin(effect_id, meta)

    def append(self, effect_id: str, state: EffectState) -> None:
        self.singles += 1
        super().append(effect_id, state)


def durable_states(path: Path, effect_id: str) -> list[str]:
    states: list[str] = []
    for line in path.read_bytes().split(b"\n")[:-1]:
        record = json.loads(line)
        for entry in record.get("entries", [record]):
            if entry["effect_id"] == effect_id:
                states.append(entry["state"])
    return states


async def test_concurrent_effects_share_records_and_run_only_after_their_record_is_durable(
    tmp_path: Path,
) -> None:
    path = tmp_path / "journal.log"
    journal = CountingJournal(path)
    seen: dict[str, list[str]] = {}

    async def adapter(content: bytes, op: Operation) -> bytes:
        effect_id = op.operation_id.removeprefix("op-")
        seen[effect_id] = durable_states(path, effect_id)
        return b"{}"

    effects, key = managed(journal, adapter)
    outcomes = await asyncio.gather(
        *(
            effects.run(operation(key, f"e{n}"), snapshot_of(PAYLOAD), effect_id=f"e{n}")
            for n in range(60)
        )
    )
    assert {outcome.state for outcome in outcomes} == {EffectState.CONFIRMED}
    assert len(seen) == 60
    assert all(
        states == ["intent_recorded", "authorized", "dispatched"] for states in seen.values()
    )
    assert journal.singles == 0
    assert sum(journal.batches) == 240
    assert len(journal.batches) < 240
    assert max(journal.batches) <= journal.max_batch
    lines = records(path)
    assert len(lines) < 240
    assert [line["seq"] for line in lines] == list(range(len(lines)))
    journal.close()
    reopened = FileEffectJournal(path)
    assert all(reopened.history(f"e{n}") == FULL for n in range(60))
    assert reopened.unfinished() == ()
    reopened.close()


async def test_two_concurrent_runs_of_one_effect_id_execute_it_once(tmp_path: Path) -> None:
    journal = CountingJournal(tmp_path / "journal.log")
    executed: list[str] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        executed.append(op.operation_id)
        return b"{}"

    effects, key = managed(journal, adapter)
    release = threading.Event()
    blocker = asyncio.create_task(serial(journal).call(lambda: release.wait(5)))
    await run_ready_tasks()
    runs = [
        asyncio.create_task(
            effects.run(operation(key, f"same-{n}"), snapshot_of(PAYLOAD), effect_id="same")
        )
        for n in range(2)
    ]
    others = [
        asyncio.create_task(
            effects.run(operation(key, f"o{n}"), snapshot_of(PAYLOAD), effect_id=f"o{n}")
        )
        for n in range(3)
    ]
    await run_ready_tasks()
    release.set()
    await blocker
    outcomes = await asyncio.gather(*runs, *others, return_exceptions=True)
    assert journal.batches[0] == 5
    assert sorted(type(outcome).__name__ for outcome in outcomes[:2]) == [
        "EffectOutcome",
        "EffectRecordExists",
    ]
    assert sum(isinstance(outcome, IllegalTransition) for outcome in outcomes[:2]) == 1
    assert all(getattr(outcome, "state", None) is EffectState.CONFIRMED for outcome in outcomes[2:])
    assert len(executed) == 4
    assert len([op for op in executed if op.startswith("op-same")]) == 1
    assert journal.history("same") == FULL
    journal.close()


def serial(journal: Any) -> SerialThread:
    return serial_thread_for(journal)


async def test_a_failed_batch_stops_every_effect_in_it_before_it_runs(tmp_path: Path) -> None:
    journal = CountingJournal(tmp_path / "journal.log")
    executed: list[str] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        executed.append(op.operation_id)
        return b"{}"

    effects, key = managed(journal, adapter)
    journal.fail = OSError(28, "No space left on device")
    outcomes = await asyncio.gather(
        *(
            effects.run(operation(key, f"e{n}"), snapshot_of(PAYLOAD), effect_id=f"e{n}")
            for n in range(8)
        ),
        return_exceptions=True,
    )
    assert [type(outcome) for outcome in outcomes] == [JournalUnavailable] * 8
    assert "No space left on device" in str(outcomes[0])
    assert executed == []
    journal.fail = None
    assert journal.unfinished() == ()
    journal.close()


class Grouping:
    def __init__(self) -> None:
        self.log: list[Any] = []
        self.fail: BaseException | None = None
        self.short = False

    def many(self, items: Sequence[str]) -> Sequence[Any]:
        self.log.append(tuple(items))
        if self.fail is not None:
            raise self.fail
        if self.short:
            return []
        return [ValueError(item) if item.startswith("bad") else item.upper() for item in items]

    def other(self, items: Sequence[str]) -> Sequence[Any]:
        self.log.append(("other", *items))
        return list(items)

    def read(self) -> str:
        self.log.append("read")
        return "state"


async def blocked(thread: SerialThread) -> tuple[threading.Event, "asyncio.Task[Any]"]:
    release = threading.Event()
    entered = threading.Event()

    def wait() -> None:
        entered.set()
        release.wait(5)

    task = asyncio.create_task(thread.call(wait))
    await asyncio.to_thread(entered.wait, 5)
    return release, task


async def test_grouped_calls_batch_only_between_other_calls_and_keep_queue_order() -> None:
    thread = SerialThread()
    work = Grouping()
    release, first = await blocked(thread)
    tasks: list[asyncio.Task[Any]] = [
        asyncio.create_task(thread.call_grouped(work.many, "a")),
        asyncio.create_task(thread.call_grouped(work.many, "bad1")),
        asyncio.create_task(thread.call(work.read)),
        asyncio.create_task(thread.call_grouped(work.many, "c")),
        asyncio.create_task(thread.call_grouped(work.other, "x")),
        asyncio.create_task(thread.call_grouped(work.many, "d")),
        asyncio.create_task(thread.call_grouped(work.many, "e")),
    ]
    await run_ready_tasks()
    assert thread.pending == 8
    release.set()
    await first
    outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    assert work.log == [("a", "bad1"), "read", ("c",), ("other", "x"), ("d", "e")]
    assert outcomes[0] == "A" and outcomes[2] == "state" and outcomes[4] == "x"
    assert isinstance(outcomes[1], ValueError) and str(outcomes[1]) == "bad1"
    assert outcomes[5:] == ["D", "E"]
    assert thread.pending == 0


async def test_grouped_calls_respect_the_limit_and_fail_together() -> None:
    thread = SerialThread()
    work = Grouping()
    release, first = await blocked(thread)
    tasks = [
        asyncio.create_task(thread.call_grouped(work.many, f"i{n}", limit=3)) for n in range(7)
    ]
    await run_ready_tasks()
    release.set()
    await first
    assert await asyncio.gather(*tasks) == [f"I{n}" for n in range(7)]
    assert [len(batch) for batch in work.log] == [3, 3, 1]
    work.fail = OSError("disk")
    release, first = await blocked(thread)
    tasks = [asyncio.create_task(thread.call_grouped(work.many, f"j{n}")) for n in range(4)]
    await run_ready_tasks()
    release.set()
    await first
    outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    assert [type(outcome) for outcome in outcomes] == [OSError] * 4
    work.fail = None
    work.short = True
    with pytest.raises(RuntimeError, match="0 outcomes returned for 1 items"):
        await thread.call_grouped(work.many, "k")
    with pytest.raises(
        ValueError, match="_internal/runtime/runs/offload.py: limit: must be at least 1"
    ):
        await thread.call_grouped(work.many, "k", limit=0)


@FORKING
async def test_grouped_calls_queued_at_a_fork_are_abandoned_in_the_child() -> None:
    thread = SerialThread()
    work = Grouping()
    release, first = await blocked(thread)
    tasks = [asyncio.create_task(thread.call_grouped(work.many, f"i{n}")) for n in range(3)]
    await run_ready_tasks()
    orphans = tuple(thread._pending)
    threading.Timer(0.2, release.set).start()

    def child() -> str:
        kinds = sorted(
            type(orphan.future.exception()).__name__ for orphan in orphans if orphan.future.done()
        )
        return json.dumps([kinds, work.log, thread.pending])

    kinds, log, pending = json.loads(in_forked_child(child))
    assert pending == 0 and log in ([], [["i0", "i1", "i2"]])
    assert kinds.count(WorkAbandoned.__name__) in (0, 3)
    await first
    assert await asyncio.gather(*tasks) == ["I0", "I1", "I2"]
    assert work.log == [("i0", "i1", "i2")]


@FORKING
def test_a_forked_child_cannot_write_the_parents_journal(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    journal.begin("p1", META)

    def child() -> str:
        seen: list[str] = []
        for write in (
            lambda: journal.begin("c1", META),
            lambda: journal.append("p1", EffectState.AUTHORIZED),
            lambda: journal.write_many([begin("c2"), begin("c3")]),
            lambda: FileEffectJournal(path),
        ):
            try:
                write()
                seen.append("written")
            except (JournalClosed, JournalLocked) as error:
                seen.append(f"{type(error).__name__}: {error}")
        return json.dumps(seen)

    seen = json.loads(in_forked_child(child))
    assert len(seen) == 4
    for refusal in seen[:3]:
        assert refusal.startswith("JournalClosed: ext/storage/journal.py: ")
        assert f"journal was opened in process {os.getpid()} and cannot be written" in refusal
    assert seen[3].startswith("JournalLocked: ")
    journal.begin("p2", META)
    journal.close()
    reopened = FileEffectJournal(path)
    assert reopened.unfinished() == ("p1", "p2")
    reopened.close()
    assert [line["seq"] for line in records(path)] == [0, 1]


@FORKING
def test_closing_in_the_parent_releases_the_lock_while_a_forked_child_lives(
    tmp_path: Path,
) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    hold, release = os.pipe()
    ready, started = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(release)
        os.write(started, b"1")
        os.read(hold, 1)
        os._exit(0)
    os.close(hold)
    os.close(started)
    try:
        assert os.read(ready, 1) == b"1"
        journal.close()
        FileEffectJournal(path).close()
    finally:
        os.close(release)
        os.close(ready)
        os.waitpid(pid, 0)


@FORKING
def test_a_forked_child_cannot_write_the_parents_ledger(tmp_path: Path) -> None:
    ledger = FileRecordingLedger(tmp_path / "ledger.log", Entry)
    ledger.append(Entry("a"))

    def child() -> str:
        try:
            ledger.append(Entry("b"))
        except JournalClosed as error:
            return str(error)
        return "written"

    assert "ledger was opened in process" in in_forked_child(child)
    ledger.append(Entry("c"))
    assert [entry.name for entry in ledger.entries()] == ["a", "c"]
    ledger.close()
