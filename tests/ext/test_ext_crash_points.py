"""Crash points in multi-step writes: each step fails once, then a restart checks what is left."""

import asyncio
import os
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.core.effects.journal import EffectMeta
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.ext import fileio
from motif.agent.ext.audit.jsonl import JsonlAuditSink
from motif.agent.ext.audit.outbox import OutboxShipper
from motif.agent.ext.replay import recording
from motif.agent.ext.replay.recording import (
    FileRecordVault,
    Recorder,
    RecordingEntry,
    RecordingLedger,
    RecordVault,
    Vault,
    VaultCapacityExceeded,
)
from motif.agent.ext.storage import chainlog
from motif.agent.ext.storage.anchor import FileHeadAnchor
from motif.agent.ext.storage.errors import PersistenceError
from motif.agent.ext.storage.journal import FileEffectJournal

S = EffectState


class Crash(BaseException):
    """The process stops here: no handler of ordinary errors runs past this point."""


@dataclass(frozen=True)
class Point:
    """Fail the ``call``-th call (from 0) of ``owner.name``, before or after it takes effect."""

    owner: object
    name: str
    call: int = 0
    after: bool = False
    failure: Callable[[], BaseException] = lambda: Crash("crash point")

    @property
    def label(self) -> str:
        owner = getattr(self.owner, "__name__", type(self.owner).__name__).rsplit(".", 1)[-1]
        failure = type(self.failure()).__name__
        when = "after" if self.after else "before"
        return f"{owner}.{self.name}#{self.call}-{when}-{failure}"


@contextmanager
def crashing_at(point: Point, *, residue: bool = False) -> Iterator[list[int]]:
    """Inject the failure; with ``residue`` cleanup unlinks do nothing, as after a real crash."""
    seen = [0]
    original = getattr(point.owner, point.name)

    def step(*args: Any, **kwargs: Any) -> Any:
        number = seen[0]
        seen[0] += 1
        if number != point.call:
            return original(*args, **kwargs)
        if not point.after:
            raise point.failure()
        original(*args, **kwargs)
        raise point.failure()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(point.owner, point.name, step)
        if residue:
            patch.setattr(Path, "unlink", lambda *_args, **_kwargs: None)
        yield seen


# Outbox: insert, record the offset, then rotate (truncate, reset the offset).


def audit_event(number: int) -> AuditEvent:
    return AuditEvent(
        event_id=f"e{number}",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=AuditEventType.RUN_STARTED,
        run_id="run",
    )


class Warehouse:
    """The receiving side; it keeps every insert so a record shipped twice shows."""

    def __init__(self) -> None:
        self.inserted: list[str] = []

    def insert(self, records: Sequence[Mapping[str, Any]]) -> None:
        self.inserted.extend(record["event_id"] for record in records)


def ship_until_idle(path: Path, warehouse: Warehouse) -> None:
    shipper = OutboxShipper(path, warehouse.insert, rotate_bytes=1)
    for _ in range(20):
        if shipper.ship_once() == 0:
            return
    pytest.fail("the outbox did not drain")


BEFORE_THE_OFFSET = "before_the_offset"
OUTBOX_POINTS = [
    (Point(Warehouse, "insert"), False),
    (Point(Warehouse, "insert", after=True), BEFORE_THE_OFFSET),
    (Point(fileio, "write_fully"), BEFORE_THE_OFFSET),
    (Point(os, "replace"), BEFORE_THE_OFFSET),
    (Point(os, "replace", after=True), False),
    (Point(fileio, "fsync_directory"), False),
    (Point(os, "ftruncate"), False),
    (Point(os, "ftruncate", after=True), False),
    (Point(os, "replace", call=1), False),
    (Point(os, "replace", call=1, after=True), False),
    (Point(fileio, "fsync_directory", call=1), False),
]


@pytest.mark.parametrize("appended_after", [0, 1, 6])
@pytest.mark.parametrize(
    ("point", "may_repeat"),
    [pytest.param(point, repeat, id=point.label) for point, repeat in OUTBOX_POINTS],
)
def test_the_outbox_loses_no_record_across_a_crash_at_each_step(
    tmp_path: Path, point: Point, may_repeat: object, appended_after: int
) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    for number in range(3):
        log.append(audit_event(number))
    warehouse = Warehouse()
    shipper = OutboxShipper(path, lambda records: warehouse.insert(records), rotate_bytes=1)
    with crashing_at(point) as seen, pytest.raises(Crash):
        shipper.ship_once()
    assert seen[0] > point.call
    for number in range(3, 3 + appended_after):
        log.append(audit_event(number))
    ship_until_idle(path, warehouse)
    appended = [f"e{number}" for number in range(3 + appended_after)]
    assert sorted(set(warehouse.inserted)) == sorted(appended)
    repeated = sorted(name for name, count in Counter(warehouse.inserted).items() if count > 1)
    # Why: the offset is recorded after the insert, so a crash in between ships the batch
    # again (event ids let the receiver drop it); a crash anywhere else must ship nothing twice.
    assert repeated == (["e0", "e1", "e2"] if may_repeat == BEFORE_THE_OFFSET else [])


# FileEffectJournal: compaction on open stages a snapshot, swaps it in, then moves the anchor.


KEY = b"k" * 32
META = EffectMeta((OperationKind.TOOL_CALL, "crm", "update"), "a" * 64, RecoveryMode.STATUS_LOOKUP)
DROPPABLE = frozenset({"c:run1:parse:1", "c:run1:parse:3"})


def open_journal(directory: Path, *, anchored: bool) -> FileEffectJournal:
    anchor = FileHeadAnchor(directory / "j.anchor", KEY) if anchored else None
    return FileEffectJournal(directory / "j.log", anchor)


EFFECT_IDS = (
    *(f"c:{run_key}:parse:{number}" for run_key in ("run1", "=stable") for number in (1, 2, 3)),
    "g:pay.charge:x",
)


def write_effects(journal: FileEffectJournal) -> None:
    for run_key in ("run1", "=stable"):
        for number, last in ((1, S.CONFIRMED), (2, None), (3, S.FAILED)):
            effect_id = f"c:{run_key}:parse:{number}"
            journal.begin(effect_id, META)
            journal.append(effect_id, S.AUTHORIZED)
            journal.append(effect_id, S.DISPATCHED)
            if last is not None:
                journal.append(effect_id, last)
    journal.begin("g:pay.charge:x", META)
    journal.append("g:pay.charge:x", S.AUTHORIZED)


def view(journal: FileEffectJournal) -> dict[str, object]:
    held: dict[str, object] = {
        effect_id: (None, ())
        if journal.state_of(effect_id) is None
        else (journal.state_of(effect_id), journal.history(effect_id))
        for effect_id in EFFECT_IDS
    }
    return held | {"unfinished": sorted(journal.unfinished())}


def assert_same_effects(reopened: dict[str, object], before: dict[str, object]) -> None:
    """Every effect keeps its history, except settled calls of ended runs, which may be gone."""
    for effect_id, held in before.items():
        if effect_id in DROPPABLE and reopened[effect_id] == (None, ()):
            continue
        assert reopened[effect_id] == held, effect_id


def os_error() -> BaseException:
    return OSError("disk full")


STAGING_POINTS = (
    Point(chainlog, "write_fully"),
    Point(chainlog, "write_fully", failure=os_error),
    Point(os, "fsync"),
    Point(os, "fsync", failure=os_error),
    Point(os, "link"),
    Point(os, "link", failure=os_error),
    Point(os, "link", after=True),
    Point(os, "replace"),
    Point(os, "replace", failure=os_error),
    Point(os, "replace", after=True),
    Point(chainlog, "fsync_directory"),
    Point(chainlog, "fsync_directory", failure=os_error),
)
ANCHOR_POINTS = (Point(FileHeadAnchor, "record"), Point(FileHeadAnchor, "record", after=True))
JOURNAL_CASES = [
    pytest.param(point, anchored, id=f"{point.label}-{'anchored' if anchored else 'plain'}")
    for point in STAGING_POINTS + ANCHOR_POINTS
    for anchored in (False, True)
    if anchored or point.owner is not FileHeadAnchor
]


@pytest.mark.parametrize("residue", [False, True], ids=["cleaned", "residue"])
@pytest.mark.parametrize(("point", "anchored"), JOURNAL_CASES)
def test_a_crash_while_compacting_on_open_keeps_every_effect_or_refuses_to_open(
    tmp_path: Path, point: Point, anchored: bool, residue: bool
) -> None:
    with open_journal(tmp_path, anchored=anchored) as journal:
        write_effects(journal)
        before = view(journal)
    with crashing_at(point, residue=residue) as seen:
        try:
            open_journal(tmp_path, anchored=anchored).close()
        except (Crash, OSError, PersistenceError):
            pass
    assert seen[0] > point.call, "the crash point was never reached"
    for _ in range(2):
        try:
            reopened = open_journal(tmp_path, anchored=anchored)
        except PersistenceError:
            return  # refusing to open is loud, never a silent loss
        with reopened:
            assert_same_effects(view(reopened), before)
            assert reopened.state_of("c:run1:parse:2") is S.DISPATCHED


def test_a_crash_between_archiving_and_swapping_leaves_a_journal_that_opens(
    tmp_path: Path,
) -> None:
    with open_journal(tmp_path, anchored=False) as journal:
        write_effects(journal)
        before = view(journal)
    with crashing_at(Point(os, "link", after=True)), pytest.raises(Crash):
        open_journal(tmp_path, anchored=False)
    with open_journal(tmp_path, anchored=False) as reopened:
        assert_same_effects(view(reopened), before)


# Recorder: reserve, call the adapter, store in the vault, append to the ledger.


T0 = datetime(2026, 5, 1, tzinfo=UTC)
READERS = frozenset({"replay"})
CAPACITY = 3
ME = PrincipalRef("user", "u")
OPERATION = Operation(
    kind=OperationKind.MODEL_CALL,
    principal=PrincipalContext(ME, ME, ME, "t"),
    resource="llm",
    action="complete",
    payload_digest="0" * 64,
)


def clock() -> datetime:
    return T0


def memory_vault(directory: Path) -> Vault:
    return RecordVault(clock, timedelta(hours=1), READERS, max_recordings=CAPACITY)


def file_vault(directory: Path) -> Vault:
    return FileRecordVault(directory, clock, timedelta(hours=1), READERS, max_recordings=CAPACITY)


def free_room(vault: Vault) -> int:
    """How many more recordings the vault takes; the probe reservations are given back."""
    taken: list[int] = []
    try:
        while len(taken) <= CAPACITY:
            taken.append(vault.reserve(f"probe-{len(taken)}", b"probe"))
    except VaultCapacityExceeded:
        pass
    for reservation in taken:
        vault.release(reservation)
    return len(taken)


class Remote:
    def __init__(self, behaviour: str = "ok") -> None:
        self.behaviour = behaviour
        self.calls = 0

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        self.calls += 1
        if self.behaviour == "error":
            raise ConnectionError("remote down")
        if self.behaviour == "crash":
            raise Crash("adapter")
        if self.behaviour == "hang":
            await asyncio.Event().wait()
        return b"response"


class FailingLedger(RecordingLedger):
    def append(self, entry: RecordingEntry) -> None:
        raise OSError("ledger disk full")


VAULTS = [pytest.param(memory_vault, id="memory"), pytest.param(file_vault, id="file")]


@pytest.mark.parametrize("make_vault", VAULTS)
@pytest.mark.parametrize(
    ("behaviour", "stored"), [("error", 1), ("crash", 0), ("hang", 0)], ids=lambda v: str(v)
)
async def test_a_call_that_fails_or_is_cancelled_gives_its_reservation_back(
    tmp_path: Path, make_vault: Callable[[Path], Vault], behaviour: str, stored: int
) -> None:
    vault = make_vault(tmp_path)
    call = Recorder(vault, RecordingLedger(), clock, label="t").wrap(Remote(behaviour))
    task = asyncio.ensure_future(call(b"req", OPERATION))
    await asyncio.sleep(0)
    if behaviour == "hang":
        task.cancel()
    with pytest.raises((ConnectionError, Crash, asyncio.CancelledError)):
        await task
    assert free_room(vault) == CAPACITY - stored


@pytest.mark.parametrize("make_vault", VAULTS)
async def test_a_failing_ledger_keeps_the_result_and_the_room(
    tmp_path: Path, make_vault: Callable[[Path], Vault]
) -> None:
    vault = make_vault(tmp_path)
    recorder = Recorder(vault, FailingLedger(), clock, label="t")
    assert await recorder.wrap(Remote())(b"req", OPERATION) == b"response"
    assert [call_id for call_id, _ in recorder.unrecorded] == ["t-1"]
    assert free_room(vault) == CAPACITY - 1


STORE_POINTS = [
    pytest.param(file_vault, Point(recording, "replace_file", failure=os_error), id="file-write"),
    pytest.param(
        file_vault, Point(fileio, "fsync_directory", failure=os_error), id="file-fsync-dir"
    ),
    pytest.param(
        memory_vault,
        Point(RecordVault, "_require_room", call=1, failure=lambda: VaultCapacityExceeded("full")),
        id="memory-room",
    ),
    pytest.param(
        memory_vault,
        Point(recording, "_identity", failure=lambda: MemoryError()),
        id="memory-before-lock",
    ),
    pytest.param(
        file_vault,
        Point(recording, "_identity", failure=lambda: MemoryError()),
        id="file-before-lock",
    ),
]


@pytest.mark.parametrize(("make_vault", "point"), STORE_POINTS)
async def test_a_failing_store_keeps_the_result_and_leaks_no_reservation(
    tmp_path: Path, make_vault: Callable[[Path], Vault], point: Point
) -> None:
    vault = make_vault(tmp_path)
    remote = Remote()
    recorder = Recorder(vault, RecordingLedger(), clock, label="t")
    with crashing_at(point) as seen:
        result = await recorder.wrap(remote)(b"req", OPERATION)
    assert seen[0] > point.call
    assert (result, remote.calls) == (b"response", 1)
    assert [call_id for call_id, _ in recorder.unrecorded] == ["t-1"]
    held = len(list(tmp_path.glob("*.recording.json")))
    assert free_room(vault) == CAPACITY - held
    if isinstance(vault, FileRecordVault):
        assert free_room(file_vault(tmp_path)) == CAPACITY - held
