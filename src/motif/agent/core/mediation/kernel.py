import inspect
import secrets
import threading
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from motif.agent.core.checks import require_count, require_nonempty_text
from motif.agent.core.digest import Snapshot, digest_of_bytes
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.runs.clock import Clock
from motif.agent.core.runs.run_identity import OpenRuns

MODULE = "core/mediation/kernel.py"

PERMIT_ID_BYTES = 32
DEFAULT_ADAPTER_ID = "adapter"
DEFAULT_POLICY_VERSION = "policy-1"
MODEL_ACTION = "complete"
DEFAULT_MAX_OUTSTANDING_PERMITS = 4096


class OperationKind(StrEnum):
    INVOKE = "invoke"
    MODEL_CALL = "model_call"
    SERVICE_CALL = "service_call"
    TOOL_CALL = "tool_call"
    STATE_WRITE = "state_write"
    RELEASE = "release"


class ExecutionMode(StrEnum):
    DELEGATED = "delegated"
    SERVICE = "service"


class MediationDenied(Exception):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class DeniedBeforeDispatch(MediationDenied): ...


Route = tuple[OperationKind, str, str]


@dataclass(frozen=True)
class Operation:
    kind: OperationKind
    principal: PrincipalContext
    resource: str
    action: str
    payload_digest: str
    mode: ExecutionMode = ExecutionMode.DELEGATED
    purpose_id: str | None = None
    run_id: str = ""
    operation_id: str = ""
    parent_operation_id: str | None = None
    effect_id: str = ""

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "resource", self.resource)
        require_nonempty_text(MODULE, "action", self.action)
        require_nonempty_text(MODULE, "payload_digest", self.payload_digest)

    @property
    def route(self) -> Route:
        return (self.kind, self.resource, self.action)


Adapter = Callable[[bytes, Operation], Awaitable[bytes]]
Rule = Callable[[Operation], str | None]
ExecutionGuard = Callable[[Operation], str | None]
AsyncExecutionGuard = Callable[[Operation], Awaitable[str | None]]
PayloadGuard = Callable[[Operation, bytes], str | None | Awaitable[str | None]]
"""Sees the exact payload the adapter will get; a reason refuses the call before dispatch."""


def _ignoring_payload(guard: ExecutionGuard | AsyncExecutionGuard) -> PayloadGuard:
    def check(operation: Operation, content: bytes) -> str | None | Awaitable[str | None]:
        return guard(operation)

    return check


def discard_pending(pending: object) -> None:
    close = getattr(pending, "close", None)
    if callable(close):
        close()


@dataclass(frozen=True)
class Permit:
    permit_id: str = field(repr=False)
    operation: Operation
    executor: str | None = None

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "permit_id", self.permit_id)


@dataclass(frozen=True)
class _Binding:
    route: Route
    adapter_id: str
    adapter_generation: int
    policy_epoch: int
    policy_version: str


@dataclass(frozen=True)
class _PermitRecord:
    operation: Operation
    expires_at: datetime
    binding: _Binding
    executor: str | None


class Kernel:
    def __init__(
        self,
        *,
        adapters: Mapping[Route, Adapter],
        rules: Sequence[Rule],
        clock: Clock,
        permit_ttl: timedelta,
        adapter_ids: Mapping[Route, str] | None = None,
        policy_version: str = DEFAULT_POLICY_VERSION,
        execution_guards: Sequence[ExecutionGuard | AsyncExecutionGuard] = (),
        open_runs: OpenRuns,
        max_outstanding_permits: int = DEFAULT_MAX_OUTSTANDING_PERMITS,
        payload_guards: Sequence[PayloadGuard] = (),
    ) -> None:
        require_count(MODULE, "max_outstanding_permits", max_outstanding_permits, at_least=1)
        self._max_outstanding_permits = max_outstanding_permits
        self._open_runs = open_runs
        self._adapters = dict(adapters)
        self._adapter_ids = {route: DEFAULT_ADAPTER_ID for route in self._adapters}
        self._adapter_ids.update(adapter_ids or {})
        self._adapter_generations = {route: 1 for route in self._adapters}
        self._rules = tuple(rules)
        self._execution_guards: tuple[PayloadGuard, ...] = (
            *(_ignoring_payload(guard) for guard in execution_guards),
            *payload_guards,
        )
        self._clock = clock
        self._permit_ttl = permit_ttl
        self._policy_version = policy_version
        self._policy_epoch = 0
        self._outstanding: dict[str, _PermitRecord] = {}
        self._lock = threading.RLock()

    def replace_adapter(self, route: Route, adapter: Adapter, adapter_id: str) -> None:
        with self._lock:
            self._adapters[route] = adapter
            self._adapter_ids[route] = adapter_id
            self._adapter_generations[route] = self._adapter_generations.get(route, 0) + 1

    def add_execution_guard(self, guard: ExecutionGuard | AsyncExecutionGuard) -> None:
        with self._lock:
            self._execution_guards = (*self._execution_guards, _ignoring_payload(guard))

    def add_payload_guard(self, guard: PayloadGuard) -> None:
        with self._lock:
            self._execution_guards = (*self._execution_guards, guard)

    def registered_routes(self) -> frozenset[Route]:
        with self._lock:
            return frozenset(self._adapters)

    def set_policy_version(self, policy_version: str) -> None:
        with self._lock:
            self._policy_version = policy_version
            self._policy_epoch += 1

    def authorize(self, operation: Operation, executor: str | None = None) -> Permit:
        binding = self._binding_for(operation.route)
        if binding is None:
            kind, resource, action = operation.route
            raise MediationDenied(
                RefusalReason.UNREGISTERED_OPERATION,
                f"{MODULE}: route: {kind.value} '{resource}.{action}' has no registered "
                "adapter; pass its provider to the runtime, for example "
                "Runtime.development(providers=[...])",
            )
        for rule in self._rules:
            reason = rule(operation)
            if reason is not None:
                raise MediationDenied(reason)
        if not self._open_runs.is_active(operation.run_id):
            raise MediationDenied(RefusalReason.RUN_NOT_OPEN)
        permit_id = secrets.token_urlsafe(PERMIT_ID_BYTES)
        record = _PermitRecord(operation, self._clock() + self._permit_ttl, binding, executor)
        with self._lock:
            self._reserve_permit_slot()
            self._outstanding[permit_id] = record
        return Permit(permit_id, operation, executor)

    def _reserve_permit_slot(self) -> None:
        if len(self._outstanding) < self._max_outstanding_permits:
            return
        now = self._clock()
        for permit_id in [k for k, v in self._outstanding.items() if now >= v.expires_at]:
            del self._outstanding[permit_id]
        if len(self._outstanding) >= self._max_outstanding_permits:
            raise MediationDenied(RefusalReason.PERMIT_CAPACITY_EXCEEDED)

    def cancel(self, permit_id: str, executor: str | None) -> None:
        """Drop an unused permit so it stops counting against capacity; a wrong executor cannot."""
        with self._lock:
            record = self._outstanding.get(permit_id)
            if record is not None and record.executor in (None, executor):
                del self._outstanding[permit_id]

    async def execute(
        self, permit_id: str, payload: Snapshot, executor: str | None = None
    ) -> bytes:
        return await (await self.start_awaiting_guards(permit_id, payload, executor))

    async def start_awaiting_guards(
        self,
        permit_id: str,
        payload: Snapshot,
        executor: str | None = None,
        *,
        dispatch_by: float | None = None,
    ) -> Awaitable[bytes]:
        record = self._admitted(permit_id, payload, executor)
        checked = 0
        while True:
            checked = await self._check_execution_guards(record.operation, payload, checked)
            started = self._start_dispatch(record, payload, dispatch_by, checked)
            if started is not None:
                return started

    def _admitted(self, permit_id: str, payload: Snapshot, executor: str | None) -> _PermitRecord:
        record = self._consume(permit_id, executor)
        if self._clock() >= record.expires_at:
            raise MediationDenied(RefusalReason.PERMIT_EXPIRED)
        if record.binding != self._binding_for(record.operation.route):
            raise MediationDenied(RefusalReason.BINDING_CHANGED)
        if digest_of_bytes(payload.content) != record.operation.payload_digest:
            raise MediationDenied(RefusalReason.PAYLOAD_MISMATCH)
        return record

    def _start_dispatch(
        self, record: _PermitRecord, payload: Snapshot, dispatch_by: float | None, checked: int
    ) -> Awaitable[bytes] | None:
        """Call the adapter, or None when a guard was added after the guards were checked."""
        with self._lock:
            if len(self._execution_guards) != checked:
                return None
            if not self._open_runs.is_active(record.operation.run_id):
                raise MediationDenied(RefusalReason.RUN_NOT_OPEN)
            if dispatch_by is not None and time.monotonic() >= dispatch_by:
                raise DeniedBeforeDispatch(RefusalReason.DISPATCH_DEADLINE_PASSED)
            if self._clock() >= record.expires_at:
                raise MediationDenied(RefusalReason.PERMIT_EXPIRED)
            if record.binding != self._binding_for(record.operation.route):
                raise MediationDenied(RefusalReason.BINDING_CHANGED)
            adapter = self._adapters[record.operation.route]
            return adapter(payload.content, record.operation)

    async def _check_execution_guards(
        self, operation: Operation, payload: Snapshot, checked: int
    ) -> int:
        """Run the guards from index checked on and return how many are now checked."""
        with self._lock:
            guards = self._execution_guards
        for guard in guards[checked:]:
            try:
                outcome = guard(operation, payload.content)
                reason = await outcome if inspect.isawaitable(outcome) else outcome
            except Exception as error:
                raise MediationDenied(RefusalReason.EXECUTION_GUARD_FAILED) from error
            if reason is not None:
                raise MediationDenied(reason)
        return len(guards)

    def _binding_for(self, route: Route) -> _Binding | None:
        with self._lock:
            if route not in self._adapters:
                return None
            return _Binding(
                route,
                self._adapter_ids[route],
                self._adapter_generations[route],
                self._policy_epoch,
                self._policy_version,
            )

    def _consume(self, permit_id: str, executor: str | None) -> _PermitRecord:
        with self._lock:
            record = self._outstanding.get(permit_id)
            if record is None:
                raise MediationDenied(RefusalReason.PERMIT_UNKNOWN_OR_CONSUMED)
            if record.executor is not None and record.executor != executor:
                raise MediationDenied(RefusalReason.EXECUTOR_MISMATCH)
            del self._outstanding[permit_id]
        if not self._open_runs.is_active(record.operation.run_id):
            raise MediationDenied(RefusalReason.RUN_NOT_OPEN)
        return record


__all__ = [
    "Adapter",
    "AsyncExecutionGuard",
    "DEFAULT_MAX_OUTSTANDING_PERMITS",
    "DeniedBeforeDispatch",
    "ExecutionGuard",
    "ExecutionMode",
    "Kernel",
    "MODEL_ACTION",
    "MediationDenied",
    "Operation",
    "OperationKind",
    "PayloadGuard",
    "Permit",
    "Route",
    "Rule",
    "discard_pending",
]
