import json
import threading

import psycopg

from motif.agent.core.audit import AuditEvent, AuditUnavailable, audit_record

INSERT = (
    "INSERT INTO audit_events (event_id, run_id, event_type, operation_id, occurred_at, record) "
    "VALUES (%s, %s, %s, %s, %s, %s::jsonb)"
)


class PostgresAuditSink:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._lock = threading.Lock()
        self._connection: psycopg.Connection | None = None

    def append(self, event: AuditEvent) -> None:
        record = audit_record(event)
        row = (
            event.event_id,
            event.run_id,
            event.event_type.value,
            event.operation_id,
            event.timestamp,
            json.dumps(record, ensure_ascii=False),
        )
        with self._lock:
            try:
                self._connected().execute(INSERT, row)
            except psycopg.Error as error:
                self._discard()
                raise AuditUnavailable(f"pg_audit.py: append: {type(error).__name__}") from error

    def _connected(self) -> psycopg.Connection:
        if self._connection is None or self._connection.closed:
            self._connection = psycopg.connect(self._dsn, autocommit=True, connect_timeout=5)
        return self._connection

    def _discard(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = None
