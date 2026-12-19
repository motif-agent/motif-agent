import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from tystio.agent.ext.fileio import append_owned, lock_shared, open_regular
from tystio.agent.kernel.audit import (
    AuditEvent,
    AuditRecordInvalid,
    AuditUnavailable,
    audit_event_from_record,
    audit_record,
)
from tystio.agent.kernel.checks import require_count
from tystio.agent.kernel.digest import canonical_bytes, strict_json

MODULE = "ext/audit/jsonl.py"

LINE_END = b"\n"
LOCK_WAIT_SECONDS = 30.0
DEFAULT_MAX_LOG_BYTES = 256 * 1024 * 1024


@dataclass(frozen=True)
class AuditLogRead:
    events: tuple[AuditEvent, ...]
    torn_tail: bool
    invalid_lines: tuple[int, ...]


class JsonlAuditSink:
    def __init__(self, path: str | Path, *, durable: bool = True) -> None:
        self._path = Path(path)
        self._durable = durable

    @property
    def path(self) -> Path:
        return self._path

    def append(self, event: AuditEvent) -> None:
        self._append("append", (_encoded(event),))

    def append_many(self, events: Sequence[AuditEvent]) -> None:
        lines = tuple(_encoded(event) for event in events)
        if lines:
            self._append("append_many", lines)

    def _append(self, action: str, lines: Sequence[bytes]) -> None:
        try:
            append_owned(
                self._path,
                b"".join(lines),
                durable=self._durable,
                lock_seconds=LOCK_WAIT_SECONDS,
                line_end=LINE_END,
                is_whole_line=_is_audit_line,
            )
        except OSError as error:
            raise AuditUnavailable(f"{MODULE}: {action}: {self._path}: {error}") from error


def _encoded(event: AuditEvent) -> bytes:
    return canonical_bytes(audit_record(event)) + LINE_END


def _is_audit_line(line: bytes) -> bool:
    return _parse_line(line) is not None


def _read_locked(path: Path, max_bytes: int) -> bytes:
    with os.fdopen(open_regular(path), "rb") as handle:
        lock_shared(handle.fileno())
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AuditUnavailable(
            f"{MODULE}: read_audit_log: {path}: the log is larger than {max_bytes} bytes"
        )
    return data


def _parse_line(line: bytes) -> AuditEvent | None:
    try:
        record = strict_json(line)
        if not isinstance(record, dict):
            return None
        return audit_event_from_record(record)
    except (ValueError, RecursionError):
        return None


def read_audit_log(path: str | Path, *, max_bytes: int = DEFAULT_MAX_LOG_BYTES) -> AuditLogRead:
    """Any owner's log is read, but never through a link at the path or past ``max_bytes``."""
    require_count(MODULE, "max_bytes", max_bytes, at_least=1)
    log_path = Path(path)
    try:
        data = _read_locked(log_path, max_bytes)
    except OSError as error:
        raise AuditUnavailable(f"{MODULE}: read_audit_log: {log_path}: {error}") from error
    lines = data.split(LINE_END)
    unterminated_tail = lines.pop()
    events: list[AuditEvent] = []
    invalid_lines: list[int] = []
    for number, line in enumerate(lines, start=1):
        event = _parse_line(line)
        if event is None:
            invalid_lines.append(number)
        else:
            events.append(event)
    torn_tail = False
    if unterminated_tail:
        tail_event = _parse_line(unterminated_tail)
        if tail_event is None:
            torn_tail = True
        else:
            events.append(tail_event)
    return AuditLogRead(tuple(events), torn_tail, tuple(invalid_lines))


def events_for_run(path: str | Path, run_id: str) -> tuple[AuditEvent, ...]:
    """A run's events; a line that is not an audit record refuses the read, a torn tail does not."""
    log = read_audit_log(path)
    if log.invalid_lines:
        raise AuditRecordInvalid(
            f"{MODULE}: events_for_run: {path}: lines {list(log.invalid_lines)} are not "
            "audit records; read_audit_log lists the events that are"
        )
    return tuple(event for event in log.events if event.run_id == run_id)


__all__ = ["AuditLogRead", "JsonlAuditSink", "events_for_run", "read_audit_log"]
