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
from motif.agent.core.mediation.kernel import Adapter, Operation
from motif.agent.core.runs.clock import Clock
from motif.agent.ext.fileio import fsync_directory, replace_file

OWNER_ONLY_DIRECTORY = 0o700
DEFAULT_MAX_RECORDINGS = 10_000
DEFAULT_MAX_RECORDING_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_SINGLE_RECORDING_BYTES = 8 * 1024 * 1024
RECORDING_SUFFIX = ".recording.json"
TEMPORARY_PREFIX = ".recording-"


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
        self, call_id: str, request: bytes, response: bytes | None, error: str | None
    ) -> None:
        with self._lock:
            expires_at = self._clock() + self._retention
            recording = Recording(call_id, request, response, error, expires_at)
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

    def find(self, reader: str, request_digest: str, occurrence: int) -> Recording | None:
        _require_reader(self._readers, reader)
        now = self._clock()
        with self._lock:
            held = list(self._by_request.get(request_digest, []))
        candidates = [i for i in held if i.expires_at > now]
        return candidates[occurrence] if occurrence < len(candidates) else None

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
        self, call_id: str, request: bytes, response: bytes | None, error: str | None
    ) -> None:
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
            recording = Recording(
                str(document["call_id"]),
                request,
                _decoded(document["response"]),
                None if document["error"] is None else str(document["error"]),
                datetime.fromisoformat(document["expires_at"]),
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

    def find(self, reader: str, request_digest: str, occurrence: int) -> Recording | None:
        _require_reader(self._readers, reader)
        candidates = [r for digest, r in self._unexpired() if digest == request_digest]
        return candidates[occurrence] if occurrence < len(candidates) else None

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
    ) -> None:
        self._vault = vault
        self._ledger = ledger
        self._clock = clock
        self._label = label
        self._model_id = model_id
        self._prompt_version = prompt_version
        self._call_id = call_id
        self._count = 0

    def wrap(self, adapter: Adapter) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            self._count += 1
            given = None if self._call_id is None else self._call_id()
            call_id = given or f"{self._label}-{self._count}"
            try:
                response = await adapter(content, operation)
            except Exception as error:
                self._vault.store(call_id, content, None, f"{type(error).__name__}: {error}")
                self._append(call_id, content, None, "error")
                raise
            self._vault.store(call_id, content, response, None)
            self._append(call_id, content, response, "ok")
            return response

        return call

    def _append(self, call_id: str, request: bytes, response: bytes | None, outcome: str) -> None:
        self._ledger.append(
            RecordingEntry(
                call_id=call_id,
                label=self._label,
                request_digest=digest_of_bytes(request),
                response_digest=None if response is None else digest_of_bytes(response),
                outcome=outcome,
                model_id=self._model_id,
                prompt_version=self._prompt_version,
                recorded_at=self._clock(),
            )
        )


class Replayer:
    def __init__(
        self, vault: Vault, *, reader: str = "replay", fallback: Adapter | None = None
    ) -> None:
        self._vault = vault
        self._reader = reader
        self._fallback = fallback
        self._seen: dict[str, int] = {}
        self.hits = 0
        self.misses = 0
        self.live_calls = 0

    def adapter(self) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            digest = digest_of_bytes(content)
            occurrence = self._seen.get(digest, 0)
            self._seen[digest] = occurrence + 1
            recording = self._vault.find(self._reader, digest, occurrence)
            if recording is None:
                return await self._miss(digest, content, operation)
            self.hits += 1
            if recording.response is None:
                raise RecordedFailure(recording.error or "no response was recorded")
            return recording.response

        return call

    async def _miss(self, digest: str, content: bytes, operation: Operation) -> bytes:
        self.misses += 1
        if self._fallback is None:
            raise ReplayMiss(
                f"ext/replay/recording.py: request: no recording for digest {digest[:12]}"
            )
        self.live_calls += 1
        return await self._fallback(content, operation)
