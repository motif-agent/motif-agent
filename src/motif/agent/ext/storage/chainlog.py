import os
import re
import secrets
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, Self, runtime_checkable

from motif.agent._internal.runtime.runs import forking
from motif.agent.ext.fileio import (
    NotOwnFile,
    fsync_directory,
    group_or_other_access,
    lock_exclusive,
    open_or_create_owned,
    write_fully,
)
from motif.agent.kernel.digest import canonical_bytes, canonical_json, digest_of_bytes, strict_json

GENESIS_HASH = "0" * 64
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
CHAIN_FIELDS = frozenset({"seq", "prev"})
HASH_FIELDS = frozenset({"hash"})
SEALED_FIELDS = HASH_FIELDS | {"auth"}
READ_CHUNK = 1 << 20
TEMPORARY_NAME_BYTES = 8


@dataclass(frozen=True)
class Anchor:
    sequence: int
    head_hash: str


class HeadAnchor(Protocol):
    def record(self, sequence: int, head_hash: str) -> None: ...

    def load(self) -> Anchor | None: ...


@runtime_checkable
class RecordAuthenticator(Protocol):
    def authenticate_record(self, sequence: int, previous_auth: str, record_hash: str) -> str: ...

    def record_is_authentic(
        self, sequence: int, previous_auth: str, record_hash: str, tag: str
    ) -> bool: ...


class AnchorStatus(StrEnum):
    DISABLED = "disabled"
    VERIFIED = "verified"
    INITIALIZED = "initialized"
    CAUGHT_UP = "caught_up"


class AnchorFault(StrEnum):
    TRUNCATED = "truncated"
    MISMATCH = "mismatch"
    AHEAD = "ahead"
    MISSING = "missing"
    UNAUTHENTICATED = "unauthenticated"


@dataclass(frozen=True)
class ChainErrors:
    corrupt: type[Exception]
    locked: type[Exception]
    closed: type[Exception]
    anchor_fault: Callable[[AnchorFault, str], Exception]


@dataclass(frozen=True)
class ChainLogPolicy:
    """On open: records allowed past the anchor (None: any), adopt an absent anchor, catch it up."""

    max_records_ahead_of_anchor: int | None
    adopt_unanchored_records: bool
    catch_up_anchor_on_open: bool


@dataclass(frozen=True)
class ChainSpec:
    """What a chain log is called in messages, what its records hold and how it fails."""

    module: str
    subject: str
    body_fields: frozenset[str]
    errors: ChainErrors
    policy: ChainLogPolicy


def record_opening(keys: frozenset[str]) -> bytes:
    """The bytes a canonical record with these keys starts with, up to its first value."""
    text = canonical_json(dict.fromkeys(keys))
    return text[: text.index(":") + 1].encode("utf-8")


@dataclass(frozen=True)
class SealedLine:
    data: bytes
    record_hash: str
    chain_auth: str


class ChainLog(ABC):
    """A hash-chained JSON Lines file; subclasses apply records and may override the hooks."""

    replay_errors: tuple[type[Exception], ...] = (KeyError, ValueError, TypeError)

    def __init__(
        self,
        path: Path | str,
        spec: ChainSpec,
        *,
        anchor: HeadAnchor | None,
        require_anchor: bool,
    ) -> None:
        if require_anchor and anchor is None:
            module = spec.module
            raise ValueError(f"{module}: {path}: require_anchor needs an anchor")
        self._path = Path(path)
        self._spec = spec
        self._anchor = anchor
        held: object = anchor
        self._authenticator = held if isinstance(held, RecordAuthenticator) else None
        self._require_anchor = require_anchor
        self._anchor_status = AnchorStatus.DISABLED
        self._pinned: Anchor | None = None
        self._hash_at_pinned: str | None = None
        self._last_hash = GENESIS_HASH
        self._last_auth = GENESIS_HASH
        self._next_sequence = 0
        self._valid_end = 0
        self._tail_needs_cleanup = False
        self._recovered_partial_tail = False
        self._closed = False
        self._mutating = threading.RLock()
        self._owner_pid = os.getpid()
        self._descriptor = self._open_locked()
        try:
            self._pinned = None if self._anchor is None else self._anchor.load()
            if self._pinned is not None and self._pinned.sequence == 0:
                self._hash_at_pinned = GENESIS_HASH
            self._replay(self._read_everything())
            self._reconcile_with_anchor()
        except BaseException:
            self._release()
            raise
        forking.track_across_fork(self)

    def before_fork(self) -> None:
        return

    def after_fork_in_parent(self) -> None:
        return

    def after_fork_in_child(self) -> None:
        self._mutating = threading.RLock()
        if not self._closed:
            self._release()

    @property
    def owner_pid(self) -> int:
        return self._owner_pid

    @property
    def path(self) -> Path:
        return self._path

    @property
    def recovered_partial_tail(self) -> bool:
        return self._recovered_partial_tail

    @property
    def anchor_status(self) -> AnchorStatus:
        return self._anchor_status

    def close(self) -> None:
        if not self._closed:
            self._release()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        error_type: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def _chain_base_of(self, record: Mapping[str, Any]) -> tuple[object, object, object] | None:
        """For a first record that continues a replaced file: its sequence, prev hash and auth."""
        return None

    def _check_replacement(self, body: Mapping[str, Any]) -> None:
        """Raise if a replacement record read back from disk does not hold what the log holds."""
        return

    @abstractmethod
    def _apply_replayed(self, body: Mapping[str, Any]) -> None:
        """Apply one record body read on open; an error in replay_errors marks its line corrupt."""

    def _record_shapes(self) -> tuple[frozenset[str], ...]:
        """Every body field set a record of this log can have, to recognize a torn first line."""
        return (self._spec.body_fields,)

    def _body_fields_of(self, record: Mapping[str, Any]) -> frozenset[str]:
        """The body fields this record must have, picked among the shapes by the record itself."""
        return self._spec.body_fields

    def _on_anchor_write_failed(self) -> None:
        """Called when the anchor refuses a record already written; by default the log closes."""
        self._release()

    def _message(self, reason: str) -> str:
        return f"{self._spec.module}: {self._path}: {reason}"

    def _open_locked(self) -> int:
        spec = self._spec
        try:
            descriptor, created = open_or_create_owned(self._path, os.O_RDWR | os.O_APPEND)
        except NotOwnFile as refused:
            raise spec.errors.corrupt(f"{spec.module}: {refused}") from refused
        try:
            lock_exclusive(descriptor, wait=False)
        except BlockingIOError:
            os.close(descriptor)
            raise spec.errors.locked(
                self._message(f"{spec.subject} is already open elsewhere")
            ) from None
        except BaseException:
            os.close(descriptor)
            raise
        try:
            exposure = group_or_other_access(descriptor)
            if exposure is not None:
                raise spec.errors.corrupt(self._message(exposure))
            if created:
                fsync_directory(self._path.resolve().parent)
        except BaseException:
            os.close(descriptor)
            raise
        return descriptor

    def _release(self) -> None:
        self._closed = True
        os.close(self._descriptor)

    def _require_open(self) -> None:
        if os.getpid() != self._owner_pid:
            raise self._spec.errors.closed(
                self._message(
                    f"{self._spec.subject} was opened in process {self._owner_pid} and cannot "
                    f"be written from forked process {os.getpid()}: the fork shares the file "
                    "lock and a stale copy of the chain; open it again in this process"
                )
            )
        if self._closed:
            raise self._spec.errors.closed(self._message(f"{self._spec.subject} is closed"))

    def _read_everything(self) -> bytes:
        chunks: list[bytes] = []
        offset = 0
        while True:
            chunk = os.pread(self._descriptor, READ_CHUNK, offset)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
            offset += len(chunk)

    def _corrupt(self, line_number: int, reason: str) -> Exception:
        return self._spec.errors.corrupt(self._message(f"line {line_number}: {reason}"))

    def _replay(self, data: bytes) -> None:
        lines = data.split(b"\n")
        partial_tail = lines.pop()
        offset = 0
        for index, raw in enumerate(lines):
            self._replay_line(index + 1, raw)
            offset += len(raw) + 1
        self._valid_end = offset
        # Why: the next write truncates a torn tail; a lone line that does not start like a
        # record may be another file at this path, so it is refused instead of cut.
        if partial_tail and not lines and not self._starts_a_record(partial_tail):
            raise self._corrupt(
                1,
                f"the file holds no {self._spec.subject} record, only other content with no "
                "line end; it is left as it is",
            )
        if partial_tail:
            self._recovered_partial_tail = True
            self._tail_needs_cleanup = True

    def _starts_a_record(self, partial_tail: bytes) -> bool:
        """Whether a lone unfinished first line is the torn start of a record of this log."""
        try:
            record = strict_json(partial_tail.decode("utf-8"))
        except (ValueError, RecursionError):
            return any(
                partial_tail[: len(opening)] == opening[: len(partial_tail)]
                for opening in self._record_openings()
            )
        if not isinstance(record, dict):
            return False
        return set(record) - {"auth"} == self._body_fields_of(record) | {"hash"}

    def _record_openings(self) -> tuple[bytes, ...]:
        sealed = SEALED_FIELDS if self._authenticator is not None else HASH_FIELDS
        openings = (record_opening(shape | sealed) for shape in self._record_shapes())
        return tuple(dict.fromkeys(openings))

    def _replay_line(self, line_number: int, raw: bytes) -> None:
        try:
            record = strict_json(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise self._corrupt(line_number, "line is not valid JSON") from None
        if not isinstance(record, dict):
            raise self._corrupt(line_number, "record has unexpected fields")
        self._adopt_chain_base(line_number, record)
        body_fields = self._body_fields_of(record)
        if set(record) - {"auth"} != body_fields | {"hash"}:
            raise self._corrupt(line_number, "record has unexpected fields")
        body = {name: record[name] for name in body_fields}
        sequence = record["seq"]
        if type(sequence) is not int or sequence != self._next_sequence:
            raise self._corrupt(line_number, "sequence number is out of order")
        if record["prev"] != self._last_hash:
            raise self._corrupt(line_number, "hash chain is broken")
        try:
            expected_hash = digest_of_bytes(canonical_bytes(body))
        except ValueError:
            raise self._corrupt(line_number, "record is not canonically encodable") from None
        if record["hash"] != expected_hash:
            raise self._corrupt(line_number, "record hash does not match its content")
        self._check_authenticator(line_number, record)
        try:
            self._apply_replayed(body)
        except self.replay_errors as error:
            raise self._corrupt(line_number, f"record is not applicable: {error}") from None
        self._next_sequence += 1
        self._last_hash = record["hash"]
        if self._pinned is not None and self._next_sequence == self._pinned.sequence:
            self._hash_at_pinned = self._last_hash

    def _can_be_replaced(self) -> bool:
        """Whether a replaced file can be checked on open: no anchor, or one that signs records."""
        # Why: a replacement's first record names the chain it continues in its own fields; only
        # a record authenticator binds them. A plain anchor vouches for the head hash alone, so
        # one forged record at the anchored sequence would stand in for everything before it.
        return self._anchor is None or self._authenticator is not None

    def _adopt_chain_base(self, line_number: int, record: Mapping[str, Any]) -> None:
        base = self._chain_base_of(record) if line_number == 1 else None
        if base is None:
            return
        if not self._can_be_replaced():
            raise self._anchor_fault(
                AnchorFault.UNAUTHENTICATED,
                "line 1 continues a replaced file, which only an anchor that authenticates "
                "records can vouch for; refusing to adopt it",
            )
        sequence, previous_hash, previous_auth = base
        if (
            type(sequence) is not int
            or sequence < 1
            or not isinstance(previous_hash, str)
            or not HASH_PATTERN.fullmatch(previous_hash)
            or not isinstance(previous_auth, str)
        ):
            raise self._corrupt(1, "record does not name the chain it continues")
        self._next_sequence = sequence
        self._last_hash = previous_hash
        self._last_auth = previous_auth
        pinned = self._pinned
        if pinned is not None and pinned.sequence <= sequence:
            # Why: records before the base are gone, so only an anchor at the base itself
            # can be checked; an older one cannot vouch for this file.
            self._hash_at_pinned = previous_hash if pinned.sequence == sequence else None

    def _check_authenticator(self, line_number: int, record: Mapping[str, Any]) -> None:
        authenticator = self._authenticator
        if authenticator is None:
            if "auth" in record:
                raise self._corrupt(
                    line_number, "record is authenticated but no anchor key is configured"
                )
            return
        tag = record.get("auth")
        if isinstance(tag, str) and authenticator.record_is_authentic(
            self._next_sequence, self._last_auth, record["hash"], tag
        ):
            self._last_auth = tag
            return
        reason = (
            "record has no authenticator although an anchor key is configured: the log "
            "predates authenticated records or was not written by the key holder"
            if tag is None
            else "record authenticator does not verify"
        )
        pinned = self._pinned
        if pinned is not None and self._next_sequence >= pinned.sequence:
            raise self._anchor_fault(
                AnchorFault.UNAUTHENTICATED,
                f"record {line_number} ahead of the anchor has no valid authenticator: "
                f"refusing to adopt it ({reason})",
            )
        raise self._corrupt(line_number, reason)

    def _anchor_fault(self, fault: AnchorFault, reason: str) -> Exception:
        return self._spec.errors.anchor_fault(fault, self._message(reason))

    def _reconcile_with_anchor(self) -> None:
        if self._anchor is None:
            return
        pinned = self._pinned
        if pinned is None:
            self._adopt_unanchored_records(self._anchor)
            return
        records_after_anchor = self._next_sequence - pinned.sequence
        if records_after_anchor < 0:
            raise self._anchor_fault(
                AnchorFault.TRUNCATED,
                f"{self._next_sequence} records found but the anchor vouches for {pinned.sequence}",
            )
        if self._hash_at_pinned != pinned.head_hash:
            raise self._anchor_fault(
                AnchorFault.MISMATCH,
                f"head hash at record {pinned.sequence} differs from the anchor",
            )
        limit = self._spec.policy.max_records_ahead_of_anchor
        if limit is not None and records_after_anchor > limit:
            raise self._anchor_fault(
                AnchorFault.AHEAD,
                f"{records_after_anchor} records are ahead of the anchor, at most {limit} "
                "is a crash window",
            )
        if records_after_anchor > 0 and self._spec.policy.catch_up_anchor_on_open:
            self._anchor.record(self._next_sequence, self._last_hash)
            self._anchor_status = AnchorStatus.CAUGHT_UP
        else:
            self._anchor_status = AnchorStatus.VERIFIED

    def _adopt_unanchored_records(self, anchor: HeadAnchor) -> None:
        if self._next_sequence == 0:
            anchor.record(0, GENESIS_HASH)
            self._pinned = Anchor(0, GENESIS_HASH)
            self._hash_at_pinned = GENESIS_HASH
            self._anchor_status = AnchorStatus.VERIFIED
            return
        adopts = self._spec.policy.adopt_unanchored_records
        if self._require_anchor or not adopts or self._authenticator is not None:
            raise self._anchor_fault(
                AnchorFault.MISSING,
                f"{self._next_sequence} records found but no anchor exists",
            )
        anchor.record(self._next_sequence, self._last_hash)
        self._anchor_status = AnchorStatus.INITIALIZED

    def _seal(self, fields: Mapping[str, Any]) -> SealedLine:
        body = {"seq": self._next_sequence, "prev": self._last_hash, **fields}
        record_hash = digest_of_bytes(canonical_bytes(body))
        sealed = {**body, "hash": record_hash}
        chain_auth = self._last_auth
        if self._authenticator is not None:
            chain_auth = self._authenticator.authenticate_record(
                self._next_sequence, self._last_auth, record_hash
            )
            sealed["auth"] = chain_auth
        line = (canonical_json(sealed) + "\n").encode("utf-8")
        return SealedLine(line, record_hash, chain_auth)

    def _commit_sealed(self, sealed: SealedLine) -> None:
        self._write_durably(sealed.data)
        self._next_sequence += 1
        self._last_hash = sealed.record_hash
        self._last_auth = sealed.chain_auth
        self._valid_end += len(sealed.data)

    def _advance_anchor(self) -> None:
        if self._anchor is None:
            return
        try:
            self._anchor.record(self._next_sequence, self._last_hash)
        except BaseException:
            self._on_anchor_write_failed()
            raise

    def _commit_record(self, fields: Mapping[str, Any]) -> None:
        # Why: the record is fsynced before the anchor moves, so a crash in between leaves
        # one record ahead of the anchor; the policies allow that one and no more.
        self._commit_sealed(self._seal(fields))
        self._advance_anchor()

    def _stage_replacement(
        self, fields: Mapping[str, Any], archive: Path
    ) -> tuple[int, SealedLine]:
        """Put a record continuing the chain at the path, the old file at archive; or neither."""
        # Why: the record is written to a locked temporary file, read back and checked before
        # it takes the path, so a failure before that leaves the old file in place untouched.
        sealed = self._seal(fields)
        temporary = self._path.with_name(
            f".{self._path.name}.{secrets.token_hex(TEMPORARY_NAME_BYTES)}.new"
        )
        descriptor = self._write_replacement(temporary, sealed.data)
        linked = False
        try:
            os.link(self._path, archive, follow_symlinks=False)
            linked = True
            os.replace(temporary, self._path)
        except BaseException:
            os.close(descriptor)
            temporary.unlink(missing_ok=True)
            if linked:
                archive.unlink(missing_ok=True)
            raise
        return descriptor, sealed

    def _adopt_replacement(self, descriptor: int, sealed: SealedLine) -> None:
        """Continue the log in the staged replacement; an error here closes the log."""
        os.close(self._descriptor)
        self._descriptor = descriptor
        self._next_sequence += 1
        self._last_hash = sealed.record_hash
        self._last_auth = sealed.chain_auth
        self._valid_end = len(sealed.data)
        self._tail_needs_cleanup = False
        self._recovered_partial_tail = False
        try:
            fsync_directory(self._path.resolve().parent)
        except BaseException:
            self._release()
            raise
        self._advance_anchor()

    def _write_replacement(self, temporary: Path, data: bytes) -> int:
        spec = self._spec
        try:
            descriptor, created = open_or_create_owned(temporary, os.O_RDWR | os.O_APPEND)
        except NotOwnFile as refused:
            raise spec.errors.corrupt(f"{spec.module}: {refused}") from refused
        try:
            if not created:
                raise spec.errors.corrupt(self._message(f"{temporary} already exists"))
            lock_exclusive(descriptor, wait=False)
            write_fully(descriptor, data)
            os.fsync(descriptor)
            if os.pread(descriptor, len(data) + 1, 0) != data:
                raise spec.errors.corrupt(self._message("replacement did not read back as written"))
            record = strict_json(data.decode("utf-8"))
            body = {name: record[name] for name in self._body_fields_of(record)}
            if digest_of_bytes(canonical_bytes(body)) != record["hash"]:
                raise spec.errors.corrupt(self._message("replacement record hash does not match"))
            self._check_replacement(body)
        except BaseException:
            os.close(descriptor)
            if created:
                temporary.unlink(missing_ok=True)
            raise
        return descriptor

    def _write_durably(self, line: bytes) -> None:
        if self._tail_needs_cleanup:
            os.ftruncate(self._descriptor, self._valid_end)
            os.fsync(self._descriptor)
            self._tail_needs_cleanup = False
        self._tail_needs_cleanup = True
        write_fully(self._descriptor, line)
        os.fsync(self._descriptor)
        self._tail_needs_cleanup = False


__all__ = [
    "CHAIN_FIELDS",
    "GENESIS_HASH",
    "HASH_FIELDS",
    "HASH_PATTERN",
    "SEALED_FIELDS",
    "Anchor",
    "AnchorFault",
    "AnchorStatus",
    "ChainErrors",
    "ChainLog",
    "ChainLogPolicy",
    "ChainSpec",
    "HeadAnchor",
    "RecordAuthenticator",
    "SealedLine",
    "record_opening",
]
