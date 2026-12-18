import os
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import Self

from motif.agent._internal.runtime.runs import forking
from motif.agent.ext import forked_connections
from motif.agent.ext.fileio import group_or_other_access, open_or_create_owned, open_owned
from motif.agent.kernel.audit import (
    AuditEvent,
    AuditRecordInvalid,
    AuditUnavailable,
    audit_event_from_record,
    audit_record,
)
from motif.agent.kernel.digest import canonical_json, strict_json

MODULE = "ext/audit/sqlite.py"

IN_MEMORY_DATABASE = ":memory:"
SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS audit_events ("
    "sequence INTEGER PRIMARY KEY, "
    "event_id TEXT NOT NULL UNIQUE, "
    "run_id TEXT NOT NULL, "
    "event_type TEXT NOT NULL, "
    "operation_id TEXT, "
    "parent_operation_id TEXT, "
    "timestamp TEXT NOT NULL, "
    "record TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS audit_events_run_id ON audit_events (run_id, sequence)",
)
INSERT_EVENT = (
    "INSERT INTO audit_events "
    "(event_id, run_id, event_type, operation_id, parent_operation_id, timestamp, record) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)"
)
SELECT_RUN = "SELECT sequence, record FROM audit_events WHERE run_id = ? ORDER BY sequence"


def _exposure_of(path: Path, *, create: bool) -> str | None:
    if create:
        descriptor, _ = open_or_create_owned(path, os.O_RDWR)
    else:
        descriptor = open_owned(path, os.O_RDONLY)
    try:
        return group_or_other_access(descriptor)
    finally:
        os.close(descriptor)


def _require_owner_only_files(path: Path) -> None:
    exposures = {path: _exposure_of(path, create=True)}
    for suffix in SIDECAR_SUFFIXES:
        sidecar = path.with_name(path.name + suffix)
        try:
            exposures[sidecar] = _exposure_of(sidecar, create=False)
        except FileNotFoundError:
            continue
    for exposed, exposure in exposures.items():
        if exposure is not None:
            raise AuditUnavailable(f"{MODULE}: open: {exposed}: {exposure}")


def _open_connection(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    expected = "memory" if str(path) == IN_MEMORY_DATABASE else "wal"
    try:
        (journal_mode,) = connection.execute("PRAGMA journal_mode=WAL").fetchone()
        if journal_mode != expected:
            raise sqlite3.OperationalError(
                f"{MODULE}: open_connection: journal mode is {journal_mode}, not {expected}"
            )
        connection.execute("PRAGMA synchronous=FULL")
        for statement in SCHEMA:
            connection.execute(statement)
    except BaseException:
        connection.close()
        raise
    return connection


def _row_of(event: AuditEvent) -> tuple[object, ...]:
    record = audit_record(event)
    return (
        record["event_id"],
        record["run_id"],
        record["event_type"],
        record["operation_id"],
        record["parent_operation_id"],
        record["timestamp"],
        canonical_json(record),
    )


class SqliteAuditSink:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        try:
            if str(self._path) != IN_MEMORY_DATABASE:
                _require_owner_only_files(self._path)
        except OSError as error:
            raise AuditUnavailable(f"{MODULE}: open: {self._path}: {error}") from error
        try:
            self._connection: sqlite3.Connection | None = _open_connection(self._path)
        except sqlite3.Error as error:
            raise AuditUnavailable(f"{MODULE}: open: {self._path}: {error}") from error
        self._reopen = False
        forking.track_across_fork(self)

    def before_fork(self) -> None:
        return

    def after_fork_in_parent(self) -> None:
        return

    def after_fork_in_child(self) -> None:
        self._lock = threading.Lock()
        if self._connection is not None:
            forked_connections.park(self._connection)
            self._connection = None
            self._reopen = True

    @property
    def path(self) -> Path:
        return self._path

    def _open(self, action: str) -> sqlite3.Connection:
        if self._reopen:
            try:
                self._connection = _open_connection(self._path)
            except sqlite3.Error as error:
                raise AuditUnavailable(
                    f"{MODULE}: {action}: {self._path}: reopen after fork: {error}"
                ) from error
            self._reopen = False
        if self._connection is None:
            raise AuditUnavailable(f"{MODULE}: {action}: {self._path}: sink is closed")
        return self._connection

    def append(self, event: AuditEvent) -> None:
        row = _row_of(event)
        with self._lock:
            connection = self._open("append")
            try:
                connection.execute(INSERT_EVENT, row)
            except sqlite3.Error as error:
                raise AuditUnavailable(
                    f"{MODULE}: append: {self._path}: event {event.event_id} not recorded: {error}"
                ) from error

    def append_many(self, events: Sequence[AuditEvent]) -> None:
        rows = [_row_of(event) for event in events]
        if not rows:
            return
        with self._lock:
            connection = self._open("append_many")
            try:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    connection.executemany(INSERT_EVENT, rows)
                    connection.execute("COMMIT")
                except BaseException:
                    if connection.in_transaction:
                        connection.execute("ROLLBACK")
                    raise
            except sqlite3.Error as error:
                raise AuditUnavailable(
                    f"{MODULE}: append_many: {self._path}: "
                    f"none of {len(rows)} events recorded: {error}"
                ) from error

    def events_for_run(self, run_id: str) -> tuple[AuditEvent, ...]:
        with self._lock:
            connection = self._open("events_for_run")
            try:
                rows = connection.execute(SELECT_RUN, (run_id,)).fetchall()
            except sqlite3.Error as error:
                raise AuditUnavailable(
                    f"{MODULE}: events_for_run: {self._path}: {error}"
                ) from error
        events: list[AuditEvent] = []
        for sequence, text in rows:
            try:
                events.append(audit_event_from_record(strict_json(text)))
            except (ValueError, AttributeError, RecursionError) as error:
                raise AuditRecordInvalid(
                    f"{MODULE}: events_for_run: {self._path}: row {sequence}: {error}"
                ) from error
        return tuple(events)

    def close(self) -> None:
        with self._lock:
            self._reopen = False
            connection, self._connection = self._connection, None
        if connection is not None:
            connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


__all__ = ["IN_MEMORY_DATABASE", "SqliteAuditSink"]
