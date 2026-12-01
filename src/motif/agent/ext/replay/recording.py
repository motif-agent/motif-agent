import base64
import json
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from motif.agent.core.digest import canonical_json, digest_of_bytes
from motif.agent.core.mediation.kernel import Adapter, Operation, Route
from motif.agent.core.runs.clock import Clock
from motif.agent.ext.fileio import fsync_directory, replace_file
from motif.agent.ext.redaction import redacted

OWNER_ONLY_DIRECTORY = 0o700
DEFAULT_MAX_RECORDINGS = 10_000
DEFAULT_MAX_RECORDING_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_SINGLE_RECORDING_BYTES = 8 * 1024 * 1024
RECORDING_SUFFIX = ".recording.json"
TEMPORARY_PREFIX = ".recording-"
RECORDING_FORMAT = 2
LEGACY_FORMAT = 1
ROUTE_PARTS = 3

# One call is identified by its route (operation kind, resource, action), the digest of
# its payload and its occurrence: the position of the call among calls with the same route
# and digest, counted when the call starts, before it awaits anything. Recorder and Replayer
# both take identities from _CallSequence, so live and replayed runs number concurrent calls
# the same way. A recording with no route (format 1, or stored without one) is a legacy
# recording: it matches by digest and position only, and only for the one route a Replayer
# names as legacy_route.
type RouteKey = tuple[str, str, str]


class VaultAccessDenied(Exception): ...


class VaultCapacityExceeded(Exception): ...


class ReplayMiss(Exception): ...


class RecordedFailure(Exception): ...


class RecordingCorrupt(Exception): ...


@dataclass(frozen=True)
class Recording:
    call_id: str
    request: bytes
    response: bytes | None
    error: str | None
    expires_at: datetime
    route: RouteKey | None = None
    occurrence: int | None = None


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


def _matching(
    held: list[Recording], route: Route | RouteKey | None, occurrence: int
) -> Recording | None:
    if route is not None:
        key = route_key(route)
        return next((r for r in held if r.route == key and r.occurrence == occurrence), None)
    legacy = [r for r in held if r.route is None]
    return legacy[occurrence] if occurrence < len(legacy) else None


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
    route: RouteKey | None = None
    occurrence: int | None = None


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


def _require_reader(readers: frozenset[str], reader: str) -> None:
    if reader not in readers:
        raise VaultAccessDenied(f"ext/replay/recording.py: vault: reader '{reader}' is not allowed")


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
        if max_recordings < 1:
            raise ValueError("ext/replay/recording.py: max_recordings: must be at least 1")
        if max_bytes < 1:
            raise ValueError("ext/replay/recording.py: max_bytes: must be at least 1")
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
        route: Route | RouteKey | None = None,
        occurrence: int | None = None,
    ) -> None:
        key, occurrence = _identity(route, occurrence)
        with self._lock:
            expires_at = self._clock() + self._retention
            recording = Recording(call_id, request, response, error, expires_at, key, occurrence)
            size = _recording_bytes(recording)
            self._purge_expired()
            if self._count >= self._max_recordings or self._bytes + size > self._max_bytes:
                raise VaultCapacityExceeded(
                    f"ext/replay/recording.py: vault: capacity exceeded: {self._count} recordings "
                    "and "
                    f"{self._bytes} bytes are held (limits {self._max_recordings} and "
                    f"{self._max_bytes}); recording '{call_id}' is refused"
                )
            self._by_request.setdefault(digest_of_bytes(request), []).append(recording)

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
        route: Route | RouteKey | None = None,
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


def _identity(
    route: Route | RouteKey | None, occurrence: int | None
) -> tuple[RouteKey | None, int | None]:
    if route is None:
        return None, None
    if occurrence is None or occurrence < 0:
        raise ValueError(
            "ext/replay/recording.py: occurrence: a recording with a route needs an occurrence "
            "of at least 0"
        )
    return route_key(route), occurrence


def _stored_identity(document: dict[str, object]) -> tuple[RouteKey | None, int | None]:
    if "format" not in document:
        return None, None
    if document["format"] != RECORDING_FORMAT:
        raise ValueError(f"unsupported recording format {document['format']!r}")
    route, occurrence = document["route"], document["occurrence"]
    if route is None and occurrence is None:
        return None, None
    if (
        not isinstance(route, list)
        or len(route) != ROUTE_PARTS
        or not all(isinstance(part, str) for part in route)
    ):
        raise ValueError("route must be [kind, resource, action]")
    if type(occurrence) is not int or occurrence < 0:
        raise ValueError("occurrence must be an integer of at least 0")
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
        if max_recordings < 1:
            raise ValueError("ext/replay/recording.py: max_recordings: must be at least 1")
        if max_recording_bytes < 1:
            raise ValueError("ext/replay/recording.py: max_recording_bytes: must be at least 1")
        self._directory = Path(directory)
        self._directory.mkdir(mode=OWNER_ONLY_DIRECTORY, parents=True, exist_ok=True)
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
        route: Route | RouteKey | None = None,
        occurrence: int | None = None,
    ) -> None:
        key, occurrence = _identity(route, occurrence)
        with self._lock:
            expires_at = self._clock() + self._retention
            size = _recording_bytes(Recording(call_id, request, response, error, expires_at))
            if size > self._max_recording_bytes:
                raise VaultCapacityExceeded(
                    f"ext/replay/recording.py: vault: recording too large: {size} bytes "
                    f"(limit {self._max_recording_bytes}); recording '{call_id}' is refused"
                )
            if len(self._files()) >= self._max_recordings:
                self._purge_expired()
            held = len(self._files())
            if held >= self._max_recordings:
                raise VaultCapacityExceeded(
                    f"ext/replay/recording.py: vault: capacity exceeded: {held} recordings are "
                    "held "
                    f"(limit {self._max_recordings}); recording '{call_id}' is refused"
                )
            request_digest = digest_of_bytes(request)
            document = canonical_json(
                {
                    "call_id": call_id,
                    "request": _encoded(request),
                    "response": _encoded(response),
                    "error": error,
                    "expires_at": expires_at.isoformat(),
                    "request_digest": request_digest,
                    "format": RECORDING_FORMAT,
                    "route": None if key is None else list(key),
                    "occurrence": occurrence,
                }
            )
            path = self._directory / f"{self._next:012d}-{request_digest[:16]}{RECORDING_SUFFIX}"
            self._next += 1
            replace_file(path, document.encode("utf-8"), TEMPORARY_PREFIX)
            fsync_directory(self._directory)

    def _load(self, path: Path) -> tuple[str, Recording]:
        try:
            document = json.loads(path.read_bytes())
            request = _decoded(document["request"])
            if request is None or digest_of_bytes(request) != document["request_digest"]:
                raise ValueError("request does not match its digest")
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
        except (ValueError, KeyError, TypeError) as error:
            raise RecordingCorrupt(
                f"ext/replay/recording.py: vault: recording '{path.name}' cannot be read"
            ) from error
        return str(document["request_digest"]), recording

    def _unexpired(self) -> list[tuple[str, Recording]]:
        now = self._clock()
        loaded = [self._load(path) for path in self._files()]
        return [(digest, recording) for digest, recording in loaded if recording.expires_at > now]

    def read(self, reader: str, call_id: str) -> Recording | None:
        _require_reader(self._readers, reader)
        return next((r for _, r in self._unexpired() if r.call_id == call_id), None)

    def find(
        self,
        reader: str,
        request_digest: str,
        occurrence: int,
        *,
        route: Route | RouteKey | None = None,
    ) -> Recording | None:
        _require_reader(self._readers, reader)
        candidates = [r for digest, r in self._unexpired() if digest == request_digest]
        return _matching(candidates, route, occurrence)

    def purge_expired(self) -> int:
        with self._lock:
            return self._purge_expired()

    def _purge_expired(self) -> int:
        now = self._clock()
        expired = [path for path in self._files() if self._load(path)[1].expires_at <= now]
        for path in expired:
            path.unlink()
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
                failure = redacted(f"{type(error).__name__}: {error}", self._redact)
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
        legacy_route: Route | RouteKey | None = None,
    ) -> None:
        self._vault = vault
        self._reader = reader
        self._fallback = fallback
        self._legacy_route = None if legacy_route is None else route_key(legacy_route)
        self._calls = _CallSequence()
        self._legacy_seen: dict[str, int] = {}
        self.hits = 0
        self.misses = 0
        self.live_calls = 0

    def adapter(self) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            route, digest, occurrence = self._calls.start(content, operation)
            recording = self._vault.find(self._reader, digest, occurrence, route=route)
            if recording is None:
                recording = self._legacy(route, digest)
            if recording is None:
                return await self._miss(route, digest, content, operation)
            self.hits += 1
            if recording.response is None:
                raise RecordedFailure(recording.error or "no response was recorded")
            return recording.response

        return call

    def _legacy(self, route: RouteKey, digest: str) -> Recording | None:
        if route != self._legacy_route:
            return None
        occurrence = self._legacy_seen.get(digest, 0)
        self._legacy_seen[digest] = occurrence + 1
        return self._vault.find(self._reader, digest, occurrence)

    async def _miss(
        self, route: RouteKey, digest: str, content: bytes, operation: Operation
    ) -> bytes:
        self.misses += 1
        if self._fallback is None:
            hint = ""
            if self._legacy_route is None and self._vault.find(self._reader, digest, 0):
                hint = (
                    "; a recording without a route (an older format) has this digest and is "
                    "used only for the one route given as legacy_route"
                )
            raise ReplayMiss(
                f"ext/replay/recording.py: request: no recording for digest {digest[:12]} "
                f"on route {':'.join(route)}{hint}"
            )
        self.live_calls += 1
        return await self._fallback(content, operation)
