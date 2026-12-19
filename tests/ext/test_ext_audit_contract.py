from collections.abc import Iterator
from pathlib import Path

import pytest

from audit_contract import AuditHarness, AuditSinkContract
from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink, AsyncSqliteAuditSink
from tystio.agent.ext.audit.jsonl import JsonlAuditSink, read_audit_log
from tystio.agent.ext.audit.outbox import OutboxAuditSink
from tystio.agent.ext.audit.sqlite import SqliteAuditSink
from tystio.agent.kernel.audit import AuditEvent

RUNS = ("run-1", "run-2")
PENDING_BYTES = 1 << 20


def jsonl_events(path: Path) -> tuple[AuditEvent, ...]:
    return read_audit_log(path).events


def sqlite_events(path: Path) -> tuple[AuditEvent, ...]:
    with SqliteAuditSink(path) as store:
        return tuple(item for run in RUNS for item in store.events_for_run(run))


def closed_sqlite(path: Path) -> SqliteAuditSink:
    sink = SqliteAuditSink(path)
    sink.close()
    return sink


class TestJsonlAuditSinkContract(AuditSinkContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> AuditHarness:
        path = tmp_path / "audit.jsonl"
        return AuditHarness(
            JsonlAuditSink(path), lambda: jsonl_events(path), lambda: JsonlAuditSink(tmp_path)
        )


class TestSqliteAuditSinkContract(AuditSinkContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> Iterator[AuditHarness]:
        path = tmp_path / "audit.db"
        sink = SqliteAuditSink(path)
        yield AuditHarness(
            sink,
            lambda: sqlite_events(path),
            lambda: closed_sqlite(tmp_path / "other.db"),
            close=sink.close,
        )
        sink.close()


class TestOutboxAuditSinkContract(AuditSinkContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> AuditHarness:
        path = tmp_path / "outbox.jsonl"
        return AuditHarness(
            OutboxAuditSink(JsonlAuditSink(path), max_pending_bytes=PENDING_BYTES),
            lambda: jsonl_events(path),
            lambda: OutboxAuditSink(JsonlAuditSink(tmp_path), max_pending_bytes=PENDING_BYTES),
        )


class TestAsyncJsonlAuditSinkContract(AuditSinkContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> AuditHarness:
        path = tmp_path / "audit.jsonl"
        sink = AsyncJsonlAuditSink(path)
        return AuditHarness(
            sink,
            lambda: jsonl_events(path),
            lambda: AsyncJsonlAuditSink(tmp_path),
            close=sink.aclose,
        )


class TestAsyncSqliteAuditSinkContract(AuditSinkContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> AuditHarness:
        path = tmp_path / "audit.db"
        sink = AsyncSqliteAuditSink(path)
        return AuditHarness(
            sink,
            lambda: sqlite_events(path),
            lambda: AsyncSqliteAuditSink(tmp_path / "broken.db" / "nested.db"),
            close=sink.aclose,
        )
