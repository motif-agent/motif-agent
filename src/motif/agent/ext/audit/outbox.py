import logging
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from motif.agent.core.audit import AuditEvent, AuditUnavailable
from motif.agent.core.digest import strict_json
from motif.agent.ext.fileio import (
    NotOwnFile,
    append_owned,
    fsync_directory,
    lock_exclusive,
    lock_shared,
    open_or_create_owned,
    open_owned,
    read_owned,
    replace_file,
)

MODULE = "ext/audit/outbox.py"
OFFSET_SUFFIX = ".shipped"
QUARANTINE_SUFFIX = ".quarantine"
SHIP_LOCK_SUFFIX = ".ship-lock"
LINE_END = b"\n"
DEFAULT_BATCH_SIZE = 500
DEFAULT_ROTATE_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_READ_BYTES = 8 * 1024 * 1024

InsertRecords = Callable[[Sequence[Mapping[str, Any]]], None]


class LocalAuditLog(Protocol):
    @property
    def path(self) -> Path: ...

    def append(self, event: AuditEvent) -> None: ...


def _at_least_one(name: str, value: int) -> int:
    if value < 1:
        raise ValueError(f"{MODULE}: {name}: must be at least 1")
    return value


def offset_path(path: Path) -> Path:
    return path.with_name(path.name + OFFSET_SUFFIX)


def quarantine_path(path: Path) -> Path:
    return path.with_name(path.name + QUARANTINE_SUFFIX)


def _size_of(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def shipped_offset(path: Path) -> int:
    try:
        recorded = int(read_owned(offset_path(path)).decode("ascii").strip() or 0)
    except FileNotFoundError:
        return 0
    except NotOwnFile as refused:
        raise AuditUnavailable(f"{MODULE}: shipped_offset: {refused}") from refused
    except ValueError:
        logging.getLogger(__name__).warning(
            "%s: shipped_offset: %s: unreadable offset, shipping from the start",
            MODULE,
            offset_path(path),
        )
        return 0
    return recorded if 0 <= recorded <= _size_of(path) else 0


class OutboxAuditSink:
    def __init__(self, log: LocalAuditLog, *, max_pending_bytes: int) -> None:
        self._log = log
        self._path = Path(log.path)
        self._max_pending_bytes = _at_least_one("max_pending_bytes", max_pending_bytes)

    @property
    def path(self) -> Path:
        return self._path

    @property
    def max_pending_bytes(self) -> int:
        return self._max_pending_bytes

    def pending_bytes(self) -> int:
        """Read under a shared lock on the log, so a rotation in progress is never counted."""
        try:
            descriptor = open_owned(self._path, os.O_RDONLY)
        except FileNotFoundError:
            return 0
        except NotOwnFile as refused:
            raise AuditUnavailable(f"{MODULE}: pending_bytes: {refused}") from refused
        try:
            lock_shared(descriptor)
            return os.fstat(descriptor).st_size - shipped_offset(self._path)
        finally:
            os.close(descriptor)

    def append(self, event: AuditEvent) -> None:
        pending = self.pending_bytes()
        if pending >= self._max_pending_bytes:
            raise AuditUnavailable(
                f"{MODULE}: append: {self._path}: {pending} unshipped bytes reach the limit "
                f"{self._max_pending_bytes}"
            )
        self._log.append(event)


class OutboxShipper:
    def __init__(
        self,
        path: str | Path,
        insert: InsertRecords,
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
        rotate_bytes: int = DEFAULT_ROTATE_BYTES,
        max_read_bytes: int = DEFAULT_MAX_READ_BYTES,
    ) -> None:
        self._path = Path(path)
        self._insert = insert
        self._batch_size = _at_least_one("batch_size", batch_size)
        self._rotate_bytes = _at_least_one("rotate_bytes", rotate_bytes)
        self._max_read_bytes = _at_least_one("max_read_bytes", max_read_bytes)

    def ship_once(self) -> int:
        lock = self._path.with_name(self._path.name + SHIP_LOCK_SUFFIX)
        try:
            descriptor, _ = open_or_create_owned(lock, os.O_RDWR)
        except NotOwnFile as refused:
            raise AuditUnavailable(f"{MODULE}: ship: {refused}") from refused
        try:
            lock_exclusive(descriptor, wait=True)
            return self._ship_locked()
        finally:
            os.close(descriptor)

    def _ship_locked(self) -> int:
        start = shipped_offset(self._path)
        chunk = self._read_from(start)
        records, damaged, consumed = self._complete_lines(chunk)
        if records:
            self._insert(records)
        if damaged:
            self._quarantine(damaged)
        if consumed:
            self._record_offset(start + consumed)
        self._rotate_if_shipped()
        return len(records)

    def _read_from(self, start: int) -> bytes:
        try:
            with os.fdopen(self._open_log(os.O_RDONLY), "rb") as handle:
                if start > 0:
                    handle.seek(start - 1)
                    if handle.read(1) != LINE_END:
                        raise AuditUnavailable(
                            f"{MODULE}: ship: {offset_path(self._path)}: offset {start} is not "
                            "on a line boundary"
                        )
                return handle.read(self._max_read_bytes)
        except FileNotFoundError:
            return b""

    def _open_log(self, flags: int) -> int:
        try:
            return open_owned(self._path, flags)
        except NotOwnFile as refused:
            raise AuditUnavailable(f"{MODULE}: ship: {refused}") from refused

    def _complete_lines(self, chunk: bytes) -> tuple[list[Mapping[str, Any]], list[bytes], int]:
        records: list[Mapping[str, Any]] = []
        damaged: list[bytes] = []
        consumed = 0
        while len(records) < self._batch_size:
            end = chunk.find(LINE_END, consumed)
            if end < 0:
                if consumed == 0 and len(chunk) >= self._max_read_bytes:
                    raise AuditUnavailable(
                        f"{MODULE}: ship: {self._path}: a line is longer than "
                        f"{self._max_read_bytes} bytes"
                    )
                break
            line = chunk[consumed:end]
            consumed = end + len(LINE_END)
            if not line.strip():
                continue
            record = self._record_of(line)
            if record is None:
                damaged.append(line)
            else:
                records.append(record)
        return records, damaged, consumed

    def _record_of(self, line: bytes) -> Mapping[str, Any] | None:
        try:
            record = strict_json(line)
        except (ValueError, RecursionError):
            record = None
        if isinstance(record, dict) and isinstance(record.get("event_id"), str):
            return record
        logging.getLogger(__name__).warning(
            "%s: ship: %s: quarantined a damaged line", MODULE, self._path
        )
        return None

    def _quarantine(self, lines: list[bytes]) -> None:
        data = b"".join(line + LINE_END for line in lines)
        try:
            append_owned(quarantine_path(self._path), data, durable=True, tighten_exposed=True)
        except NotOwnFile as refused:
            raise AuditUnavailable(f"{MODULE}: quarantine: {refused}") from refused

    def _record_offset(self, offset: int) -> None:
        replace_file(offset_path(self._path), str(offset).encode("ascii"), ".shipped-")
        fsync_directory(self._path.resolve().parent)

    def _rotate_if_shipped(self) -> None:
        """Truncate before resetting the offset, so a crash between them never ships twice."""
        if _size_of(self._path) < self._rotate_bytes:
            return
        descriptor = self._open_log(os.O_RDWR)
        try:
            lock_exclusive(descriptor, wait=True)
            if os.fstat(descriptor).st_size != shipped_offset(self._path):
                return
            os.ftruncate(descriptor, 0)
            os.fsync(descriptor)
            self._record_offset(0)
        finally:
            os.close(descriptor)


__all__ = [
    "InsertRecords",
    "LocalAuditLog",
    "OutboxAuditSink",
    "OutboxShipper",
    "offset_path",
    "quarantine_path",
    "shipped_offset",
]
