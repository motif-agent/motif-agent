import base64
import os
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from motif.agent.core.checks import require_count
from motif.agent.core.digest import canonical_bytes, canonical_json, digest_of_bytes, strict_json
from motif.agent.core.mediation.kernel import Adapter, Operation, Route
from motif.agent.core.runs.clock import Clock
from motif.agent.ext.fileio import (
    OWNER_ONLY_DIRECTORY,
    NotOwnFile,
    fsync_directory,
    make_owner_only_directory,
    read_owned,
    replace_file,
)
from motif.agent.ext.redaction import redacted, withheld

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


def _recording_bytes(recording: Recording) -> int:
    return (
        len(recording.call_id.encode("utf-8", "surrogatepass"))
        + len(recording.request)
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
        self._count = 0
        self._bytes = 0
        self._lock = threading.Lock()

    def store(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        *,
        route: Route | RouteKey,
        occurrence: int,
    ) -> None:
        key = _identity(route, occurrence)
        request_digest = digest_of_bytes(request)
        kept = _stored_request(request)
        with self._lock:
            expires_at = self._clock() + self._retention
            recording = Recording(call_id, kept, response, error, expires_at, key, occurrence)
            size = _recording_bytes(recording)
            self._purge_expired()
            if self._count >= self._max_recordings or self._bytes + size > self._max_bytes:
                raise VaultCapacityExceeded(
                    f"{MODULE}: vault: capacity exceeded: {self._count} recordings "
                    "and "
                    f"{self._bytes} bytes are held (limits {self._max_recordings} and "
                    f"{self._max_bytes}); recording '{call_id}' is refused"
                )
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
        self._count = sum(len(items) for items in self._by_request.values())
        self._bytes = sum(_recording_bytes(r) for items in self._by_request.values() for r in items)
        return removed


def _encoded(content: bytes | None) -> str | None:
    return None if content is None else base64.b64encode(content).decode("ascii")


def _decoded(text: object) -> bytes | None:
    return None if text is None else base64.b64decode(str(text), validate=True)


def _identity(route: Route | RouteKey, occurrence: int) -> RouteKey:
    if type(occurrence) is not int or occurrence < 0:
        raise ValueError(f"{MODULE}: occurrence: must be an integer of at least 0")
    return route_key(route)


def _stored_identity(document: dict[str, object]) -> tuple[RouteKey, int]:
    if document.get("format") != RECORDING_FORMAT:
        raise ValueError(
            f"{MODULE}: recording format {document.get('format')!r} is not "
            f"{RECORDING_FORMAT}; recordings without a route are no longer read, record again"
        )
    route, occurrence = document["route"], document["occurrence"]
    if (
        not isinstance(route, list)
        or len(route) != ROUTE_PARTS
        or not all(isinstance(part, str) for part in route)
    ):
        raise ValueError(f"{MODULE}: route must be [kind, resource, action]")
    if type(occurrence) is not int or occurrence < 0:
        raise ValueError(f"{MODULE}: occurrence must be an integer of at least 0")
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

    def store(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        *,
        route: Route | RouteKey,
        occurrence: int,
    ) -> None:
        key = _identity(route, occurrence)
        request_digest = digest_of_bytes(request)
        kept = _stored_request(request)
        with self._lock:
            expires_at = self._clock() + self._retention
            size = _recording_bytes(
                Recording(call_id, kept, response, error, expires_at, key, occurrence)
            )
            if size > self._max_recording_bytes:
                raise VaultCapacityExceeded(
                    f"{MODULE}: vault: recording too large: {size} bytes "
                    f"(limit {self._max_recording_bytes}); recording '{call_id}' is refused"
                )
            if len(self._files()) >= self._max_recordings:
                self._purge_expired()
            held = len(self._files())
            if held >= self._max_recordings:
                raise VaultCapacityExceeded(
                    f"{MODULE}: vault: capacity exceeded: {held} recordings are "
                    "held "
                    f"(limit {self._max_recordings}); recording '{call_id}' is refused"
                )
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
                    "route": None if key is None else list(key),
                    "occurrence": occurrence,
                }
            )
            token = secrets.token_hex(RECORDING_NAME_TOKEN_BYTES)
            name = f"{self._next:012d}-{request_digest[:16]}-{token}{RECORDING_SUFFIX}"
            path = self._directory / name
            self._next += 1
            replace_file(path, document.encode("utf-8"), TEMPORARY_PREFIX)
            fsync_directory(self._directory)

    def _load(self, path: Path) -> tuple[str, Recording]:
        try:
            document = strict_json(read_owned(path))
            request = _decoded(document["request"])
            if request is None or (
                document.get("request_withheld") is not True
                and digest_of_bytes(request) != document["request_digest"]
            ):
                raise ValueError(f"{MODULE}: request does not match its digest")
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

    def wrap(self, adapter: Adapter) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            self._count += 1
            given = None if self._call_id is None else self._call_id()
            call_id = given or f"{self._label}-{self._count}"
            identity = self._calls.start(content, operation)
            try:
                response = await adapter(content, operation)
            except Exception as error:
                failure = (
                    type(error).__name__
                    if self._redact is None
                    else redacted(f"{type(error).__name__}: {error}", self._redact)
                )
                self._keep(call_id, content, None, failure, identity)
                raise
            self._keep(call_id, content, response, None, identity)
            return response

        return call

    def _keep(
        self,
        call_id: str,
        request: bytes,
        response: bytes | None,
        error: str | None,
        identity: tuple[RouteKey, str, int],
    ) -> None:
        route, digest, occurrence = identity
        self._vault.store(call_id, request, response, error, route=route, occurrence=occurrence)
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
