import asyncio
import json
import os
import sqlite3
import stat
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from forking_support import FORKING, in_forked_child
from tystio.agent.ext import fileio
from tystio.agent.ext.audit.jsonl import JsonlAuditSink, events_for_run, read_audit_log
from tystio.agent.ext.audit.sqlite import SqliteAuditSink
from tystio.agent.kernel.audit import (
    AuditEvent,
    AuditEventType,
    AuditRecordInvalid,
    AuditUnavailable,
    audit_event_from_record,
)


def event(number: int, run_id: str = "run", **extra: object) -> AuditEvent:
    return AuditEvent(
        event_id=f"e{number}",
        timestamp=datetime(2026, 1, 1, 12, number, tzinfo=UTC),
        event_type=AuditEventType.OPERATION_COMPLETED,
        run_id=run_id,
        operation_id=f"op{number}",
        attributes={"n": str(number)},
        **extra,  # type: ignore[arg-type]
    )


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_group_or_other_access_reports_open_modes(tmp_path: Path) -> None:
    path = tmp_path / "f"
    path.write_bytes(b"")
    path.chmod(0o600)
    descriptor = os.open(path, os.O_RDONLY)
    try:
        assert fileio.group_or_other_access(descriptor) is None
        path.chmod(0o640)
        assert (
            fileio.group_or_other_access(descriptor) == "file mode 640 is open to group or others"
        )
    finally:
        os.close(descriptor)


def test_replace_file_writes_owner_only_and_cleans_up_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "state.json"
    fileio.replace_file(target, b"first", ".tmp-")
    assert target.read_bytes() == b"first"
    assert mode_of(target) == 0o600

    def failing_replace(source: object, destination: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="disk full"):
        fileio.replace_file(target, b"second", ".tmp-")
    assert target.read_bytes() == b"first"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def test_write_fully_handles_short_writes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "out"
    real_write = os.write
    chunks: list[int] = []

    def one_byte(descriptor: int, data: memoryview) -> int:
        chunks.append(len(data))
        return real_write(descriptor, bytes(data[:1]))

    monkeypatch.setattr(os, "write", one_byte)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fileio.write_fully(descriptor, b"abc")
    finally:
        os.close(descriptor)
    assert path.read_bytes() == b"abc"
    assert chunks == [3, 2, 1]


def test_jsonl_sink_appends_owner_only_and_reads_back(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    assert sink.path == path
    sink.append(event(1))
    sink.append(event(2, run_id="other"))
    assert mode_of(path) == 0o600
    lines = path.read_bytes().splitlines()
    assert json.loads(lines[0])["event_id"] == "e1"
    assert json.loads(lines[0])["attributes"] == {"n": "1"}
    assert [e.event_id for e in events_for_run(path, "run")] == ["e1"]
    assert [e.event_id for e in events_for_run(path, "other")] == ["e2"]
    assert events_for_run(path, "run")[0] == event(1)


def test_jsonl_sink_refuses_a_file_exposed_to_group(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path, durable=False).append(event(1))
    path.chmod(0o644)
    with pytest.raises(AuditUnavailable, match="open to group or others"):
        JsonlAuditSink(path).append(event(2))
    assert len(path.read_bytes().splitlines()) == 1


def test_jsonl_sink_maps_os_errors_to_audit_unavailable(tmp_path: Path) -> None:
    sink = JsonlAuditSink(tmp_path / "missing-dir" / "audit.jsonl")
    with pytest.raises(AuditUnavailable, match="ext/audit/jsonl.py: append"):
        sink.append(event(1))
    with pytest.raises(AuditUnavailable, match="read_audit_log"):
        read_audit_log(tmp_path / "nope.jsonl")


def test_jsonl_append_after_torn_tail_cuts_the_fragment(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(event(1))
    with path.open("ab") as handle:
        handle.write(b'{"torn":')
    torn = read_audit_log(path)
    assert torn.torn_tail is True
    assert [e.event_id for e in torn.events] == ["e1"]
    assert [e.event_id for e in events_for_run(path, "run")] == ["e1"]
    sink.append(event(2))
    after = read_audit_log(path)
    assert after.torn_tail is False
    assert after.invalid_lines == ()
    assert [e.event_id for e in after.events] == ["e1", "e2"]
    assert [e.event_id for e in events_for_run(path, "run")] == ["e1", "e2"]


def test_jsonl_append_after_a_whole_unterminated_record_keeps_it(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(event(1))
    path.write_bytes(path.read_bytes().rstrip(b"\n"))
    sink.append(event(2))
    after = read_audit_log(path)
    assert after.invalid_lines == ()
    assert [e.event_id for e in after.events] == ["e1", "e2"]


def test_jsonl_append_cuts_a_torn_first_line(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(event(1))
    path.write_bytes(path.read_bytes()[:7])
    sink.append(event(2))
    after = read_audit_log(path)
    assert after.invalid_lines == ()
    assert [e.event_id for e in after.events] == ["e2"]


def test_jsonl_reader_accepts_a_complete_unterminated_tail_and_flags_non_objects(
    tmp_path: Path,
) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(event(1))
    record = path.read_bytes().strip()
    path.write_bytes(b"[1, 2]\n" + b"[" * 100_000 + b"\n" + record)
    read = read_audit_log(path)
    assert read.invalid_lines == (1, 2)
    assert read.torn_tail is False
    assert [e.event_id for e in read.events] == ["e1"]


def test_jsonl_reader_refuses_links_other_files_and_logs_past_the_limit(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    link = tmp_path / "link.jsonl"
    link.symlink_to(path)
    with pytest.raises(AuditUnavailable, match="read_audit_log: .*symbolic link"):
        read_audit_log(link)
    with pytest.raises(AuditUnavailable, match="is not a regular file"):
        read_audit_log(tmp_path)
    size = path.stat().st_size
    assert [e.event_id for e in read_audit_log(path, max_bytes=size).events] == ["e1"]
    with pytest.raises(AuditUnavailable, match=f"larger than {size - 1} bytes"):
        read_audit_log(path, max_bytes=size - 1)
    with pytest.raises(ValueError, match="max_bytes: must be at least 1"):
        read_audit_log(path, max_bytes=0)


def test_sqlite_sink_persists_events_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    with SqliteAuditSink(path) as sink:
        assert sink.path == path
        sink.append(event(1))
        sink.append(event(2, run_id="other"))
        sink.append(event(3))
    assert mode_of(path) == 0o600
    with SqliteAuditSink(str(path)) as reopened:
        assert [e.event_id for e in reopened.events_for_run("run")] == ["e1", "e3"]
        assert reopened.events_for_run("other") == (event(2, run_id="other"),)
        assert reopened.events_for_run("absent") == ()
    connection = sqlite3.connect(path)
    try:
        rows = connection.execute(
            "SELECT event_id, run_id, event_type, operation_id FROM audit_events ORDER BY sequence"
        ).fetchall()
    finally:
        connection.close()
    assert rows[0] == ("e1", "run", "operation.completed", "op1")


def test_sqlite_sink_rejects_duplicate_event_ids(tmp_path: Path) -> None:
    with SqliteAuditSink(tmp_path / "audit.db") as sink:
        sink.append(event(1))
        with pytest.raises(AuditUnavailable, match="event e1 not recorded"):
            sink.append(event(1))
        assert len(sink.events_for_run("run")) == 1


def test_sqlite_sink_in_memory_database_works() -> None:
    sink = SqliteAuditSink(":memory:")
    try:
        sink.append(event(1))
        assert [e.event_id for e in sink.events_for_run("run")] == ["e1"]
    finally:
        sink.close()


def test_sqlite_sink_refuses_exposed_main_file_and_sidecars(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    path.touch(mode=0o600)
    path.chmod(0o644)
    with pytest.raises(AuditUnavailable, match="audit.db: file mode 644"):
        SqliteAuditSink(path)
    path.chmod(0o600)
    sidecar = tmp_path / "audit.db-wal"
    sidecar.touch()
    sidecar.chmod(0o604)
    with pytest.raises(AuditUnavailable, match="audit.db-wal: file mode 604"):
        SqliteAuditSink(path)


def test_sqlite_sink_maps_open_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(AuditUnavailable, match="ext/audit/sqlite.py: open"):
        SqliteAuditSink(tmp_path / "no-dir" / "audit.db")

    real_connect = sqlite3.connect

    class NotWal:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self.inner = inner
            self.closed = False

        def execute(self, statement: str) -> object:
            if statement.startswith("PRAGMA journal_mode"):
                return self.inner.execute("SELECT 'delete'")
            return self.inner.execute(statement)

        def close(self) -> None:
            self.closed = True
            self.inner.close()

    opened: list[NotWal] = []

    def connect(*args: object, **kwargs: object) -> NotWal:
        wrapper = NotWal(real_connect(*args, **kwargs))  # type: ignore[call-overload]
        opened.append(wrapper)
        return wrapper

    monkeypatch.setattr(sqlite3, "connect", connect)
    with pytest.raises(AuditUnavailable, match="journal mode is delete, not wal"):
        SqliteAuditSink(tmp_path / "audit.db")
    assert opened[0].closed is True


def test_sqlite_sink_closed_refuses_and_close_is_idempotent(tmp_path: Path) -> None:
    sink = SqliteAuditSink(tmp_path / "audit.db")
    sink.close()
    sink.close()
    with pytest.raises(AuditUnavailable, match="append: .*sink is closed"):
        sink.append(event(1))
    with pytest.raises(AuditUnavailable, match="events_for_run: .*sink is closed"):
        sink.events_for_run("run")


def test_sqlite_sink_reports_corrupt_rows_and_query_failures(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    with SqliteAuditSink(path) as sink:
        sink.append(event(1))
    connection = sqlite3.connect(path)
    try:
        connection.execute("UPDATE audit_events SET record = '{\"event_id\": 1}'")
        connection.commit()
    finally:
        connection.close()
    with SqliteAuditSink(path) as sink:
        with pytest.raises(AuditRecordInvalid, match="row 1"):
            sink.events_for_run("run")
    with SqliteAuditSink(path) as sink:
        other = sqlite3.connect(path)
        try:
            other.execute("DROP TABLE audit_events")
            other.commit()
        finally:
            other.close()
        with pytest.raises(AuditUnavailable, match="events_for_run: .*no such table"):
            sink.events_for_run("run")


@pytest.mark.parametrize(
    "field", [{"run_id": "run\ud800"}, {"target": "\udfff"}, {"attributes": {"k": "\ud800"}}]
)
def test_an_event_that_cannot_be_encoded_is_refused_when_it_is_made(
    field: dict[str, object],
) -> None:
    fields: dict[str, object] = {
        "event_id": "e",
        "timestamp": datetime(2026, 1, 1, tzinfo=UTC),
        "event_type": AuditEventType.RUN_STARTED,
        "run_id": "run",
        **field,
    }
    with pytest.raises(AuditRecordInvalid, match="UTF-8"):
        AuditEvent(**fields)  # type: ignore[arg-type]


def test_a_write_that_fails_halfway_leaves_no_part_of_the_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno

    from tystio.agent.ext import fileio

    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(event(0))

    def half_then_full(descriptor: int, data: bytes) -> None:
        os.write(descriptor, data[: len(data) // 2])
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(fileio, "write_fully", half_then_full)
    with pytest.raises(AuditUnavailable):
        sink.append(event(1))
    monkeypatch.undo()
    read = read_audit_log(path)
    assert [e.event_id for e in read.events] == ["e0"]
    assert not read.torn_tail


def test_a_lock_held_elsewhere_fails_the_write_after_the_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    from tystio.agent.ext.audit import jsonl as audit_jsonl

    monkeypatch.setattr(audit_jsonl, "LOCK_WAIT_SECONDS", 0.1)
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)
    sink.append(event(0))
    holder = os.open(path, os.O_WRONLY)
    try:
        fcntl.flock(holder, fcntl.LOCK_EX)
        with pytest.raises(AuditUnavailable, match="held the lock"):
            sink.append(event(1))
    finally:
        os.close(holder)
    sink.append(event(2))
    assert [e.event_id for e in read_audit_log(path).events] == ["e0", "e2"]


async def settled_loop() -> None:
    for _ in range(3):
        await asyncio.sleep(0)


async def test_asynchronous_sinks_bound_each_write_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink, ThreadedAuditSink

    loop = asyncio.get_running_loop()
    real_time = loop.time
    skipped = 0.0
    monkeypatch.setattr(loop, "time", lambda: real_time() + skipped)
    entered = threading.Semaphore(0)
    release = threading.Event()
    write = JsonlAuditSink.append

    def held(sink: JsonlAuditSink, recorded: AuditEvent) -> None:
        entered.release()
        release.wait(10)
        write(sink, recorded)

    monkeypatch.setattr(JsonlAuditSink, "append", held)
    bounded = AsyncJsonlAuditSink(tmp_path / "audit.jsonl")
    unbounded = ThreadedAuditSink(JsonlAuditSink(tmp_path / "other.jsonl"), write_timeout=None)
    timed = asyncio.create_task(bounded.append(event(1)))
    waiting = asyncio.create_task(unbounded.append(event(2)))
    for _ in range(2):
        assert await asyncio.to_thread(entered.acquire, True, 5)
    # Why: time passes on the loop clock only, so the bound is seen without waiting for it.
    skipped += 29.0
    await settled_loop()
    assert not timed.done()
    skipped += 1.0
    with pytest.raises(AuditUnavailable, match=r"did not finish within 30.0s"):
        await timed
    skipped += 10 * 365 * 86_400.0
    await settled_loop()
    assert not waiting.done()
    release.set()
    await waiting
    await bounded.aclose()
    await unbounded.aclose()
    assert [e.event_id for e in read_audit_log(tmp_path / "audit.jsonl").events] == ["e1"]
    assert [e.event_id for e in read_audit_log(tmp_path / "other.jsonl").events] == ["e2"]


@FORKING
def test_a_forked_child_writes_through_its_own_sqlite_connection(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    sink = SqliteAuditSink(path)
    sink.append(event(0))
    parent_connection = sink._connection

    def child() -> str:
        sink.append(event(1, run_id="child"))
        return f"{sink._connection is not parent_connection}:{len(sink.events_for_run('child'))}"

    assert in_forked_child(child) == "True:1"
    sink.append(event(2))
    assert [e.event_id for e in sink.events_for_run("run")] == ["e0", "e2"]
    assert [e.event_id for e in sink.events_for_run("child")] == ["e1"]
    sink.close()


@pytest.mark.parametrize(
    ("record", "message"),
    [
        ({"event_type": ""}, "^kernel/audit.py: event_type: must be a non-empty string$"),
        (
            {"event_type": "nope", "timestamp": "2026-01-01T00:00:00+00:00"},
            "^kernel/audit.py: record: 'nope' is not a valid AuditEventType$",
        ),
    ],
)
def test_an_invalid_audit_record_names_the_module_once(
    record: dict[str, str], message: str
) -> None:
    with pytest.raises(AuditRecordInvalid, match=message):
        audit_event_from_record(record)
