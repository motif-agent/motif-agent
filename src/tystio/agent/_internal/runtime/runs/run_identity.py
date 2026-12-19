import os
import re
import secrets
import threading
import weakref
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Self, cast

from tystio.agent.kernel.checks import is_count, is_nonempty_text

MODULE = "_internal/runtime/runs/run_identity.py"

DOMAIN_BYTES = 16
DOMAIN_PATTERN = re.compile(r"[0-9a-f]{32}")
MAX_SEQUENCE = 2**63 - 1
RUN_ID_ACTIVE = "run_id_active"
RUN_ID_SUSPENDED = "run_id_suspended"
RUN_CAPACITY_EXCEEDED = "run_capacity_exceeded"
SUSPENDED_CAPACITY_EXCEEDED = "suspended_capacity_exceeded"
RECORD_FIELDS = frozenset({"domain", "sequence", "started_at", "external_id"})
TIME_LABEL = "%Y%m%dT%H%M%S.%fZ"


def _fail(path: str, reason: str) -> ValueError:
    return ValueError(f"{MODULE}: {path}: {reason}")


def _checked_domain(domain: str) -> str:
    if not isinstance(domain, str) or DOMAIN_PATTERN.fullmatch(domain) is None:
        raise _fail("domain", "must be 32 lowercase hex characters")
    return domain


@dataclass(frozen=True, slots=True)
class ExternalRunId:
    started_at: datetime
    external_id: str

    def __post_init__(self) -> None:
        if not is_nonempty_text(self.external_id):
            raise _fail("external_id", "must be a non-empty string")
        if self.started_at.tzinfo is None:
            raise _fail("started_at", "must be time-zone-aware")

    @property
    def trail_text(self) -> str:
        return f"{self.started_at.astimezone(UTC).strftime(TIME_LABEL)}_{self.external_id}"


@dataclass(frozen=True, slots=True)
class RunIdentity:
    domain: str
    sequence: int
    external: ExternalRunId

    def __post_init__(self) -> None:
        _checked_domain(self.domain)
        if not is_count(self.sequence):
            raise _fail("sequence", "must be an integer")
        if not 1 <= self.sequence <= MAX_SEQUENCE:
            raise _fail("sequence", f"must be from 1 to {MAX_SEQUENCE}")

    @property
    def key(self) -> str:
        return f"{self.domain}.{self.sequence}"

    @property
    def trail_text(self) -> str:
        return f"{self.external.trail_text}_{self.sequence}"

    def to_record(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "sequence": self.sequence,
            "started_at": self.external.started_at.isoformat(),
            "external_id": self.external.external_id,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "RunIdentity":
        if set(record) != RECORD_FIELDS:
            raise _fail("record", "has unexpected fields")
        try:
            started_at = datetime.fromisoformat(record["started_at"])
            return cls(
                record["domain"],
                record["sequence"],
                ExternalRunId(started_at, record["external_id"]),
            )
        except (TypeError, ValueError) as error:
            raise _fail("record", f"is not a run identity: {error}") from error


_SEQUENCES: "weakref.WeakSet[RunSequence]" = weakref.WeakSet()


class RunSequence:
    def __init__(self, domain: str | None = None) -> None:
        self._domain = (
            secrets.token_hex(DOMAIN_BYTES) if domain is None else _checked_domain(domain)
        )
        self._issued = 0
        self._lock = threading.Lock()
        _SEQUENCES.add(self)

    @property
    def domain(self) -> str:
        return self._domain

    def allocate(self, external: ExternalRunId) -> RunIdentity:
        with self._lock:
            if self._issued >= MAX_SEQUENCE:
                raise _fail("sequence", "run_sequence_exhausted")
            self._issued += 1
            return RunIdentity(self._domain, self._issued, external)

    def _renew_domain(self) -> None:
        self._lock = threading.Lock()
        self._domain = secrets.token_hex(DOMAIN_BYTES)

    def __copy__(self) -> Self:
        return type(self)()

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        return type(self)()

    def __reduce__(self) -> str | tuple[Any, ...]:
        raise TypeError(f"{MODULE}: RunSequence: cannot be serialized")


def _renew_sequences_in_child() -> None:
    for sequence in tuple(_SEQUENCES):
        sequence._renew_domain()


os.register_at_fork(after_in_child=_renew_sequences_in_child)


class RunNotOpen(Exception): ...


class RunAdmissionRefused(Exception):
    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{MODULE}: admit: {reason}: {detail}")
        self.reason = reason
        self.detail = detail


class AdmittedRun:
    __slots__ = ("key", "identity", "suspended", "_state")

    def __init__(self, key: str, identity: RunIdentity) -> None:
        self.key = key
        self.identity = identity
        self.suspended = False
        self._state: dict[str, Any] = {}

    def state[T](self, owner: str, factory: Callable[[], T]) -> T:
        """The owner's state, made once; a value another thread put first is kept."""
        found = self._state.get(owner)
        if found is None:
            found = self._state.setdefault(owner, factory())
        return cast(T, found)

    def peek(self, owner: str) -> Any | None:
        return self._state.get(owner)

    def put(self, owner: str, value: Any) -> None:
        self._state[owner] = value


class OpenRuns:
    def __init__(self) -> None:
        self._scopes: dict[str, AdmittedRun] = {}
        self._suspended = 0
        self._lock = threading.RLock()

    def admit(
        self,
        identity: RunIdentity,
        *,
        max_open: int,
        max_suspended: int,
        resumes_suspended: bool = False,
    ) -> AdmittedRun:
        with self._lock:
            external_id = identity.external.external_id
            same = [s for s in self._scopes.values() if _external_of(s) == external_id]
            if any(not scope.suspended for scope in same):
                raise RunAdmissionRefused(RUN_ID_ACTIVE, f"'{external_id}' is already open")
            if same and not resumes_suspended:
                raise RunAdmissionRefused(
                    RUN_ID_SUSPENDED,
                    f"'{external_id}' is suspended because its end was not audited; resume it "
                    "through its backend or release it with runtime.abandon_suspended(run_id)",
                )
            active = len(self._scopes) - self._suspended
            if active >= max_open:
                raise RunAdmissionRefused(
                    RUN_CAPACITY_EXCEEDED, f"{active} runs are open (limit {max_open})"
                )
            suspended = self._suspended - sum(1 for scope in same if scope.suspended)
            if suspended >= max_suspended:
                raise RunAdmissionRefused(
                    SUSPENDED_CAPACITY_EXCEEDED,
                    f"{suspended} runs are suspended (limit {max_suspended}); "
                    "resume or abandon them",
                )
            for scope in same:
                self._remove(scope.key)
            scope = AdmittedRun(identity.key, identity)
            self._scopes[identity.key] = scope
            return scope

    def scope(self, key: str) -> AdmittedRun:
        with self._lock:
            found = self._scopes.get(key)
            if found is not None:
                return found
            raise RunNotOpen(f"{MODULE}: scope: '{key}' is not open")

    def is_open(self, key: str) -> bool:
        with self._lock:
            return key in self._scopes

    def is_active(self, key: str) -> bool:
        with self._lock:
            scope = self._scopes.get(key)
            return scope is not None and not scope.suspended

    def peek(self, key: str) -> AdmittedRun | None:
        with self._lock:
            return self._scopes.get(key)

    def suspend(self, key: str) -> None:
        with self._lock:
            scope = self._scopes.get(key)
            if scope is not None and not scope.suspended:
                scope.suspended = True
                self._suspended += 1

    def retire(self, key: str) -> None:
        with self._lock:
            self._remove(key)

    def suspended_external_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(
                s.identity.external.external_id for s in self._scopes.values() if s.suspended
            )

    def suspended_key_of(self, external_id: str) -> str | None:
        with self._lock:
            for scope in self._scopes.values():
                if scope.suspended and _external_of(scope) == external_id:
                    return scope.key
            return None

    def _remove(self, key: str) -> None:
        scope = self._scopes.pop(key, None)
        if scope is not None and scope.suspended:
            self._suspended -= 1


def _external_of(scope: AdmittedRun) -> str:
    return scope.identity.external.external_id


__all__ = [
    "ExternalRunId",
    "MAX_SEQUENCE",
    "OpenRuns",
    "RUN_CAPACITY_EXCEEDED",
    "RUN_ID_ACTIVE",
    "RUN_ID_SUSPENDED",
    "RunAdmissionRefused",
    "RunIdentity",
    "RunNotOpen",
    "AdmittedRun",
    "RunSequence",
    "SUSPENDED_CAPACITY_EXCEEDED",
]
