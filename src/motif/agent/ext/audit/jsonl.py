import json
import os
from collections.abc import Sequence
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
    lock_exclusive_within,
    lock_shared,
    write_fully,
)

LINE_END = b"\n"
LOCK_WAIT_SECONDS = 30.0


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
        self._append_durably("append", (_encoded(event),))

    def append_many(self, events: Sequence[AuditEvent]) -> None:
        lines = tuple(_encoded(event) for event in events)
        if lines:
            self._append_durably("append_many", lines)

    def _append_durably(self, action: str, lines: Sequence[bytes]) -> None:
        try:
            self._append_lines(action, b"".join(lines))
        except OSError as error:
            raise AuditUnavailable(
                f"ext/audit/jsonl.py: {action}: {self._path}: {error}"
            ) from error

    def _append_lines(self, action: str, data: bytes) -> None:
        created = not self._path.exists()
        descriptor = os.open(self._path, os.O_RDWR | os.O_CREAT | os.O_APPEND, OWNER_ONLY_MODE)
        try:
            if not lock_exclusive_within(descriptor, LOCK_WAIT_SECONDS):
                raise AuditUnavailable(
                    f"ext/audit/jsonl.py: {action}: {self._path}: another writer held the lock "
                    f"for {LOCK_WAIT_SECONDS:g}s"
                )
            exposure = group_or_other_access(descriptor)
            if exposure is not None:
                raise AuditUnavailable(f"ext/audit/jsonl.py: {action}: {self._path}: {exposure}")
            if created and self._durable:
                fsync_directory(self._path.resolve().parent)
            size = os.fstat(descriptor).st_size
            if size and os.pread(descriptor, 1, size - 1) != LINE_END:
                data = LINE_END + data
            try:
                write_fully(descriptor, data)
                if self._durable:
                    os.fsync(descriptor)
            except OSError:
                _truncate_quietly(descriptor, size)
                raise
        finally:
            os.close(descriptor)


def _truncate_quietly(descriptor: int, size: int) -> None:
    try:
        os.ftruncate(descriptor, size)
        os.fsync(descriptor)
    except OSError:
        return


def _encoded(event: AuditEvent) -> bytes:
    return canonical_json(audit_record(event)).encode("utf-8") + LINE_END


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
            f"ext/audit/jsonl.py: read_audit_log: {log_path}: {error}"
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
