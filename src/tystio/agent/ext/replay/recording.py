import base64
import logging
import os
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from tystio.agent.ext.fileio import (
    OWNER_ONLY_DIRECTORY,
    NotOwnFile,
    fsync_directory,
    make_owner_only_directory,
    read_owned,
    replace_file,
)
from tystio.agent.ext.redaction import redacted, withheld
from tystio.agent.kernel.checks import require_count, require_nonempty_text
from tystio.agent.kernel.clock import Clock
from tystio.agent.kernel.digest import canonical_bytes, canonical_json, digest_of_bytes, strict_json
from tystio.agent.kernel.operation import Adapter, Operation, Route

MODULE = "ext/replay/recording.py"

DEFAULT_MAX_RECORDINGS = 10_000
DEFAULT_MAX_RECORDING_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_SINGLE_RECORDING_BYTES = 8 * 1024 * 1024
RECORDING_SUFFIX = ".recording.json"
TEMPORARY_PREFIX = ".recording-"
RECORDING_FORMAT = 2
RECORDING_NAME_TOKEN_BYTES = 8
ROUTE_PARTS = 3

type RouteKey = tuple[str, str, str]


class VaultAccessDenied(Exception): ...


class VaultCapacityExceeded(Exception): ...


class ReplayMiss(Exception): ...


class RecordedFailure(Exception): ...


class RecordingCorrupt(Exception): ...


class RecordingUnvouched(Exception): ...


@dataclass(frozen=True)
class Recording:
    call_id: str
    request: bytes
    response: bytes | None
    error: str | None
    expires_at: datetime
    route: RouteKey
    occurrence: int

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "call_id", self.call_id)


def route_key(route: Route | RouteKey) -> RouteKey:
    kind, resource, action = route
    return (str(kind), resource, action)


class _CallSequence:
    def __init__(self) -> None:
        self._seen: dict[tuple[RouteKey, str], int] = {}
        self._lock = threading.Lock()

    def start(self, content: bytes, operation: Operation) -> tuple[RouteKey, str, int]:
        route = route_key(operation.route)
        digest = digest_of_bytes(content)
        with self._lock:
            occurrence = self._seen.get((route, digest), 0)
            self._seen[(route, digest)] = occurrence + 1
        return route, digest, occurrence


def _matching(held: list[Recording], route: Route | RouteKey, occurrence: int) -> Recording | None:
    key = route_key(route)
    return next((r for r in held if r.route == key and r.occurrence == occurrence), None)


@dataclass(frozen=True)
class RecordingEntry:
    call_id: str
    label: str
    request_digest: str
    response_digest: str | None
    outcome: str
    model_id: str
    prompt_version: str
    recorded_at: datetime
    route: RouteKey
    occurrence: int

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "call_id", self.call_id)
        require_nonempty_text(MODULE, "label", self.label)
        require_nonempty_text(MODULE, "request_digest", self.request_digest)
        require_nonempty_text(MODULE, "outcome", self.outcome)


class RecordingLog(Protocol):
    def append(self, entry: RecordingEntry) -> None: ...

    def entries(self) -> tuple[RecordingEntry, ...]: ...


class RecordingLedger:
    def __init__(self) -> None:
        self._entries: list[RecordingEntry] = []

    def append(self, entry: RecordingEntry) -> None:
        self._entries.append(entry)

    def entries(self) -> tuple[RecordingEntry, ...]:
        return tuple(self._entries)


def _request_bytes(call_id: str, kept: bytes) -> int:
    return len(call_id.encode("utf-8", "surrogatepass")) + len(kept)


def _recording_bytes(recording: Recording) -> int:
    return (
        _request_bytes(recording.call_id, recording.request)
        + (0 if recording.response is None else len(recording.response))
        + (0 if recording.error is None else len(recording.error.encode("utf-8", "surrogatepass")))
    )


def _stored_request(request: bytes) -> bytes:
    """The request as kept: values under credential-like names withheld when it is JSON."""
    try:
        parsed = strict_json(request)
    except (ValueError, RecursionError):
        return request
    kept = withheld(parsed)
    return request if kept == parsed else canonical_bytes(kept)


def _require_reader(readers: frozenset[str], reader: str) -> None:
    if reader not in readers:
        raise VaultAccessDenied(f"{MODULE}: vault: reader '{reader}' is not allowed")


class RecordVault:
    def __init__(
        self,
        clock: Clock,
        retention: timedelta,
        readers: frozenset[str],
        *,
        max_recordings: int = DEFAULT_MAX_RECORDINGS,
        max_bytes: int = DEFAULT_MAX_RECORDING_BYTES,
    ) -> None:
        require_count(MODULE, "max_recordings", max_recordings, at_least=1)
        require_count(MODULE, "max_bytes", max_bytes, at_least=1)
        self._clock = clock
        self._retention = retention
        self._readers = readers
        self._max_recordings = max_recordings
        self._max_bytes = max_bytes
        self._by_request: dict[str, list[Recording]] = {}
        self._reserved: list[int] = []
        self._lock = threading.Lock()

    def reserve(self, call_id: str, request: bytes) -> int:
        """Hold room for one recording before its call runs; pass the result to store or release."""
        size = _request_bytes(call_id, _stored_request(request))
        with self._lock:
            self._purge_expired()
            self._require_room(call_id, size)
            self._reserved.append(size)
        return size

    def release(self, reservation: int) -> None:
        with self._lock:
            self._reserved.remove(reservation)

    def _require_room(self, call_id: str, size: int) -> None:
        held = [item for items in self._by_request.values() for item in items]
        count = len(held) + len(self._reserved)
        held_bytes = sum(_recording_bytes(item) for item in held) + sum(self._reserved)
        if count >= self._max_recordings or held_bytes + size > self._max_bytes:
            raise VaultCapacityExceeded(
                f"{MODULE}: vault: capacity exceeded: {count} recordings and "
                f"{held_bytes} bytes are held or reserved (limits {self._max_recordings} and "
                f"{self._max_bytes}); recording '{call_id}' is refused"
            )

    def store(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        *,
        route: Route | RouteKey,
        occurrence: int,
        reservation: int | None = None,
    ) -> None:
        """A ``reservation`` from reserve is given up whether or not the recording fits."""
        try:
            key = _identity(route, occurrence)
            request_digest = digest_of_bytes(request)
            kept = _stored_request(request)
        except BaseException:
            if reservation is not None:
                self.release(reservation)
            raise
        with self._lock:
            if reservation is not None:
                self._reserved.remove(reservation)
            expires_at = self._clock() + self._retention
            recording = Recording(call_id, kept, response, error, expires_at, key, occurrence)
            self._purge_expired()
            self._require_room(call_id, _recording_bytes(recording))
            self._by_request.setdefault(request_digest, []).append(recording)

    def read(self, reader: str, call_id: str) -> Recording | None:
        _require_reader(self._readers, reader)
        now = self._clock()
        with self._lock:
            for items in self._by_request.values():
                for item in items:
                    if item.call_id == call_id and item.expires_at > now:
                        return item
        return None

    def find(
        self,
        reader: str,
        request_digest: str,
        occurrence: int,
        *,
        route: Route | RouteKey,
    ) -> Recording | None:
        _require_reader(self._readers, reader)
        now = self._clock()
        with self._lock:
            held = list(self._by_request.get(request_digest, []))
        return _matching([i for i in held if i.expires_at > now], route, occurrence)

    def purge_expired(self) -> int:
        with self._lock:
            return self._purge_expired()

    def _purge_expired(self) -> int:
        removed = 0
        now = self._clock()
        for digest, items in list(self._by_request.items()):
            kept = [item for item in items if item.expires_at > now]
            removed += len(items) - len(kept)
            if kept:
                self._by_request[digest] = kept
            else:
                del self._by_request[digest]
        return removed


def _encoded(content: bytes | None) -> str | None:
    return None if content is None else base64.b64encode(content).decode("ascii")


def _decoded(text: object) -> bytes | None:
    return None if text is None else base64.b64decode(str(text), validate=True)


def _identity(route: Route | RouteKey, occurrence: int) -> RouteKey:
    require_count(MODULE, "occurrence", occurrence)
    return route_key(route)


def _stored_identity(document: dict[str, object]) -> tuple[RouteKey, int]:
    if document.get("format") != RECORDING_FORMAT:
        raise ValueError(
            f"{MODULE}: recording format {document.get('format')!r} is not "
            f"{RECORDING_FORMAT}; recordings without a route are no longer read, record again"
        )
    route = document["route"]
    occurrence = require_count(MODULE, "occurrence", document["occurrence"])
    if (
        not isinstance(route, list)
        or len(route) != ROUTE_PARTS
        or not all(isinstance(part, str) for part in route)
    ):
        raise ValueError(f"{MODULE}: route: must be [kind, resource, action]")
    return (route[0], route[1], route[2]), occurrence


class FileRecordVault:
    def __init__(
        self,
        directory: Path | str,
        clock: Clock,
        retention: timedelta,
        readers: frozenset[str],
        *,
        max_recordings: int = DEFAULT_MAX_RECORDINGS,
        max_recording_bytes: int = DEFAULT_MAX_SINGLE_RECORDING_BYTES,
    ) -> None:
        require_count(MODULE, "max_recordings", max_recordings, at_least=1)
        require_count(MODULE, "max_recording_bytes", max_recording_bytes, at_least=1)
        self._directory = Path(directory)
        make_owner_only_directory(self._directory)
        os.chmod(self._directory, OWNER_ONLY_DIRECTORY)
        self._clock = clock
        self._retention = retention
        self._readers = readers
        self._max_recordings = max_recordings
        self._max_recording_bytes = max_recording_bytes
        self._lock = threading.Lock()
        self._reserved = 0
        self._next = 1 + max(
            (
                int(prefix)
                for prefix in (path.name.split("-", 1)[0] for path in self._files())
                if prefix.isascii() and prefix.isdigit()
            ),
            default=0,
        )

    def _files(self) -> list[Path]:
        return sorted(
            path for path in self._directory.iterdir() if path.name.endswith(RECORDING_SUFFIX)
        )

    def reserve(self, call_id: str, request: bytes) -> int:
        """Hold room for one recording before its call runs; pass the result to store or release."""
        size = _request_bytes(call_id, _stored_request(request))
        with self._lock:
            self._require_room(call_id, size)
            self._reserved += 1
        return size

    def release(self, reservation: int) -> None:
        with self._lock:
            self._reserved -= 1

    def _require_room(self, call_id: str, size: int) -> None:
        if size > self._max_recording_bytes:
            raise VaultCapacityExceeded(
                f"{MODULE}: vault: recording too large: {size} bytes "
                f"(limit {self._max_recording_bytes}); recording '{call_id}' is refused"
            )
        if len(self._files()) + self._reserved >= self._max_recordings:
            self._purge_expired()
        held = len(self._files()) + self._reserved
        if held >= self._max_recordings:
            raise VaultCapacityExceeded(
                f"{MODULE}: vault: capacity exceeded: {held} recordings are held or reserved "
                f"(limit {self._max_recordings}); recording '{call_id}' is refused"
            )

    def store(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        *,
        route: Route | RouteKey,
        occurrence: int,
        reservation: int | None = None,
    ) -> None:
        """A ``reservation`` from reserve is given up whether or not the recording fits."""
        try:
            key = _identity(route, occurrence)
            request_digest = digest_of_bytes(request)
            kept = _stored_request(request)
        except BaseException:
            if reservation is not None:
                self.release(reservation)
            raise
        with self._lock:
            if reservation is not None:
                self._reserved -= 1
            expires_at = self._clock() + self._retention
            size = _recording_bytes(
                Recording(call_id, kept, response, error, expires_at, key, occurrence)
            )
            self._require_room(call_id, size)
            document = canonical_json(
                {
                    "call_id": call_id,
                    "request": _encoded(kept),
                    "request_withheld": kept != request,
                    "response": _encoded(response),
                    "error": error,
                    "expires_at": expires_at.isoformat(),
                    "request_digest": request_digest,
                    "format": RECORDING_FORMAT,
                    "route": list(key),
                    "occurrence": occurrence,
                }
            )
            token = secrets.token_hex(RECORDING_NAME_TOKEN_BYTES)
            name = f"{self._next:012d}-{request_digest[:16]}-{token}{RECORDING_SUFFIX}"
            path = self._directory / name
            self._next += 1
            replace_file(path, document.encode("utf-8"), TEMPORARY_PREFIX)

    def _load(self, path: Path) -> tuple[str, Recording]:
        try:
            document = strict_json(read_owned(path))
            request = _decoded(document["request"])
            if request is None or (
                document.get("request_withheld") is not True
                and digest_of_bytes(request) != document["request_digest"]
            ):
                raise ValueError(f"{MODULE}: request: does not match its digest")
            route, occurrence = _stored_identity(document)
            recording = Recording(
                str(document["call_id"]),
                request,
                _decoded(document["response"]),
                None if document["error"] is None else str(document["error"]),
                datetime.fromisoformat(document["expires_at"]),
                route,
                occurrence,
            )
            if (recording.expires_at.tzinfo is None) != (self._clock().tzinfo is None):
                raise ValueError(f"{MODULE}: expires_at: time zone does not match the vault clock")
        except (ValueError, KeyError, TypeError, RecursionError, NotOwnFile) as error:
            raise RecordingCorrupt(
                f"{MODULE}: vault: recording '{path.name}' cannot be read"
            ) from error
        return str(document["request_digest"]), recording

    def _present(self) -> list[tuple[Path, str, Recording]]:
        """Recordings that a concurrent purge removed between listing and reading are skipped."""
        loaded: list[tuple[Path, str, Recording]] = []
        for path in self._files():
            try:
                digest, recording = self._load(path)
            except FileNotFoundError:
                continue
            loaded.append((path, digest, recording))
        return loaded

    def _unexpired(self) -> list[tuple[str, Recording]]:
        now = self._clock()
        return [(digest, held) for _, digest, held in self._present() if held.expires_at > now]

    def read(self, reader: str, call_id: str) -> Recording | None:
        _require_reader(self._readers, reader)
        return next((r for _, r in self._unexpired() if r.call_id == call_id), None)

    def find(
        self,
        reader: str,
        request_digest: str,
        occurrence: int,
        *,
        route: Route | RouteKey,
    ) -> Recording | None:
        _require_reader(self._readers, reader)
        candidates = [r for digest, r in self._unexpired() if digest == request_digest]
        return _matching(candidates, route, occurrence)

    def purge_expired(self) -> int:
        with self._lock:
            return self._purge_expired()

    def _purge_expired(self) -> int:
        now = self._clock()
        expired = [path for path, _, held in self._present() if held.expires_at <= now]
        for path in expired:
            path.unlink(missing_ok=True)
        if expired:
            fsync_directory(self._directory)
        return len(expired)


type Vault = RecordVault | FileRecordVault


class Recorder:
    def __init__(
        self,
        vault: Vault,
        ledger: RecordingLog,
        clock: Clock,
        *,
        label: str,
        model_id: str = "",
        prompt_version: str = "",
        call_id: Callable[[], str | None] | None = None,
        redact: Callable[[str], str] | None = None,
    ) -> None:
        """Without ``redact`` a failed call keeps only the exception type, never its message."""
        require_nonempty_text(MODULE, "label", label)
        self._vault = vault
        self._ledger = ledger
        self._clock = clock
        self._label = label
        self._model_id = model_id
        self._prompt_version = prompt_version
        self._call_id = call_id
        self._redact = redact
        self._count = 0
        self._calls = _CallSequence()
        self._unrecorded: list[tuple[str, Exception]] = []

    @property
    def unrecorded(self) -> tuple[tuple[str, Exception], ...]:
        """Calls that ran but whose recording failed afterwards, with the recording failure."""
        return tuple(self._unrecorded)

    def wrap(self, adapter: Adapter) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            self._count += 1
            given = None if self._call_id is None else self._call_id()
            call_id = given or f"{self._label}-{self._count}"
            reservation = self._vault.reserve(call_id, content)
            try:
                identity = self._calls.start(content, operation)
            except BaseException:
                self._vault.release(reservation)
                raise
            try:
                response = await adapter(content, operation)
            except Exception as error:
                self._settle(
                    call_id,
                    content,
                    None,
                    self._failure(error),
                    identity=identity,
                    reservation=reservation,
                )
                raise
            except BaseException:
                self._vault.release(reservation)
                raise
            self._settle(
                call_id, content, response, None, identity=identity, reservation=reservation
            )
            return response

        return call

    def _failure(self, error: Exception) -> str:
        """Describe a failed call; an error that cannot be printed is named by its type."""
        name = type(error).__name__
        if self._redact is None:
            return name
        try:
            return redacted(f"{name}: {error}", self._redact)
        except Exception:  # noqa: BLE001 -- the call's own error must reach the caller, not this one
            return name

    def _settle(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        *,
        identity: tuple[RouteKey, str, int],
        reservation: int,
    ) -> None:
        """The call already ran, so a recording failure is kept in ``unrecorded``, never raised."""
        try:
            self._keep(
                call_id, request, response, error, identity=identity, reservation=reservation
            )
        except Exception as failure:  # noqa: BLE001 -- raising would report a call that ran as failed
            self._unrecorded.append((call_id, failure))
            logging.getLogger(__name__).warning(
                "%s: recorder: call '%s' ran but was not recorded: %s",
                MODULE,
                call_id,
                type(failure).__name__,
            )

    def _keep(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        *,
        identity: tuple[RouteKey, str, int],
        reservation: int,
    ) -> None:
        route, digest, occurrence = identity
        self._vault.store(
            call_id,
            request,
            response,
            error,
            route=route,
            occurrence=occurrence,
            reservation=reservation,
        )
        self._ledger.append(
            RecordingEntry(
                call_id=call_id,
                label=self._label,
                request_digest=digest,
                response_digest=None if response is None else digest_of_bytes(response),
                outcome="ok" if error is None and response is not None else "error",
                model_id=self._model_id,
                prompt_version=self._prompt_version,
                recorded_at=self._clock(),
                route=route,
                occurrence=occurrence,
            )
        )


class Replayer:
    def __init__(
        self,
        vault: Vault,
        *,
        reader: str = "replay",
        fallback: Adapter | None = None,
        ledger: RecordingLog | None = None,
    ) -> None:
        """A ledger must vouch for each replayed response; without one the vault is trusted."""
        self._vault = vault
        self._reader = reader
        self._fallback = fallback
        self._ledger = ledger
        self._calls = _CallSequence()
        self.hits = 0
        self.misses = 0
        self.live_calls = 0

    def adapter(self) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            route, digest, occurrence = self._calls.start(content, operation)
            recording = self._vault.find(self._reader, digest, occurrence, route=route)
            if recording is None:
                return await self._miss(route, digest, content, operation)
            self._require_vouched(recording, route, digest, occurrence)
            self.hits += 1
            if recording.response is None:
                raise RecordedFailure(recording.error or "no response was recorded")
            return recording.response

        return call

    def _require_vouched(
        self, recording: Recording, route: RouteKey, digest: str, occurrence: int
    ) -> None:
        if self._ledger is None:
            return
        held = None if recording.response is None else digest_of_bytes(recording.response)
        vouched = [
            entry.response_digest
            for entry in self._ledger.entries()
            if (entry.route, entry.request_digest, entry.occurrence) == (route, digest, occurrence)
        ]
        if held in vouched:
            return
        problem = (
            "the ledger has no entry for it"
            if not vouched
            else "its response differs from the response digest the ledger recorded"
        )
        raise RecordingUnvouched(
            f"{MODULE}: recording '{recording.call_id}' for digest {digest[:12]} on route "
            f"{':'.join(route)} is not replayed: {problem}"
        )

    async def _miss(
        self, route: RouteKey, digest: str, content: bytes, operation: Operation
    ) -> bytes:
        self.misses += 1
        if self._fallback is None:
            raise ReplayMiss(
                f"{MODULE}: request: no recording for digest {digest[:12]} "
                f"on route {':'.join(route)}"
            )
        self.live_calls += 1
        return await self._fallback(content, operation)


__all__ = [
    "FileRecordVault",
    "RecordVault",
    "RecordedFailure",
    "Recorder",
    "Recording",
    "RecordingCorrupt",
    "RecordingEntry",
    "RecordingLedger",
    "RecordingLog",
    "RecordingUnvouched",
    "ReplayMiss",
    "Replayer",
    "RouteKey",
    "Vault",
    "VaultAccessDenied",
    "VaultCapacityExceeded",
    "route_key",
]
