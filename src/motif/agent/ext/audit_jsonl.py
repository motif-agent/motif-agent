import json
import os
from dataclasses import dataclass
from pathlib import Path

from motif.agent.core.audit import (
    AuditEvent,
    AuditUnavailable,
    audit_event_from_record,
    audit_record,
)
from motif.agent.core.digest import canonical_json
from motif.agent.ext.fileio import (
    OWNER_ONLY_MODE,
    fsync_directory,
    group_or_other_access,
    lock_exclusive,
    lock_shared,
    write_fully,
)

LINE_END = b"\n"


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
        line = canonical_json(audit_record(event)).encode("utf-8") + LINE_END
        try:
            self._append_line(line)
        except OSError as error:
            raise AuditUnavailable(f"ext/audit_jsonl.py: append: {self._path}: {error}") from error

    def _append_line(self, line: bytes) -> None:
        created = not self._path.exists()
        descriptor = os.open(self._path, os.O_RDWR | os.O_CREAT | os.O_APPEND, OWNER_ONLY_MODE)
        try:
            lock_exclusive(descriptor, wait=True)
            exposure = group_or_other_access(descriptor)
            if exposure is not None:
                raise AuditUnavailable(f"ext/audit_jsonl.py: append: {self._path}: {exposure}")
            if created and self._durable:
                fsync_directory(self._path.resolve().parent)
            size = os.fstat(descriptor).st_size
            if size and os.pread(descriptor, 1, size - 1) != LINE_END:
                line = LINE_END + line
            write_fully(descriptor, line)
            if self._durable:
                os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _read_locked(path: Path) -> bytes:
    with path.open("rb") as handle:
        lock_shared(handle.fileno())
        return handle.read()


def _parse_line(line: bytes) -> AuditEvent | None:
    try:
        record = json.loads(line)
        if not isinstance(record, dict):
            return None
        return audit_event_from_record(record)
    except (ValueError, RecursionError):
        return None


def read_audit_log(path: str | Path) -> AuditLogRead:
    log_path = Path(path)
    try:
        data = _read_locked(log_path)
    except OSError as error:
        raise AuditUnavailable(
            f"ext/audit_jsonl.py: read_audit_log: {log_path}: {error}"
        ) from error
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
    return tuple(event for event in read_audit_log(path).events if event.run_id == run_id)
