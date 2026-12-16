import asyncio
import bisect
import dataclasses
import inspect
import logging
import threading
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from motif.agent.core.assurance.receipt import Verdict
from motif.agent.core.assurance.release import ReleaseDecision
from motif.agent.core.audit import (
    AsyncAuditSink,
    AuditEvent,
    AuditEventType,
    AuditSink,
    AuditUnavailable,
    EventObserver,
    TraceExchange,
    TraceLink,
    TraceScope,
)
from motif.agent.core.digest import canonical_bytes
from motif.agent.core.effects.state import EffectState
from motif.agent.core.mediation.authorization import Decision
from motif.agent.core.mediation.kernel import Adapter, Operation, Route
from motif.agent.core.runs.clock import Clock
from motif.agent.core.runs.ids import new_id
from motif.agent.core.runs.loops import PerLoop
from motif.agent.core.signing import hmac_tag
from motif.agent.sdk.agents.nodes import route_text
from motif.agent.sdk.errors import SdkError

MODULE = "sdk/audit/emitter.py"
PRINCIPAL_FINGERPRINT_LABEL = "motif-audit-principal-v1"
PRINCIPAL_FINGERPRINT_PREFIX = "hmac:v1:"
PRINCIPAL_FINGERPRINT_HEX = 32
AUDIT_UNAVAILABLE = "audit_unavailable"
RUNTIME_RUN_ID = "runtime"
RUN_IDENTITY_ATTRIBUTE = "run_identity"
POLICY_TARGET = "policy"
RUN_EVENTS = frozenset(
    {AuditEventType.RUN_STARTED, AuditEventType.RUN_COMPLETED, AuditEventType.RUN_FAILED}
)
RUN_END_EVENTS = frozenset({AuditEventType.RUN_COMPLETED, AuditEventType.RUN_FAILED})
UNRECORDED_ATTRIBUTE = "audit.unrecorded"
PRE_DISPATCH_TRANSITIONS = frozenset({EffectState.INTENT_RECORDED, EffectState.AUTHORIZED})
OBSERVE_SITE = "observe"
LINK_SITE = "link"
ACTIVATE_SITE = "activate"
EXCHANGE_SITE = "record_exchange"
TRACE_SITES = (LINK_SITE, ACTIVATE_SITE, EXCHANGE_SITE)


class Outcome(StrEnum):
    """An audit decision that no verdict, release or approval names."""

    COMPLETED = "completed"
    CONSUMED = "consumed"


AuditDecision = Verdict | ReleaseDecision | Decision | EffectState | Outcome


class AuditWriteFailed(SdkError, AuditUnavailable): ...


class AuditAsyncRequired(SdkError): ...


class FailureTally:
    def __init__(self, module: str, logger: str) -> None:
        self._module = module
        self._logger = logging.getLogger(logger)
        self._counts: dict[tuple[str, str], int] = {}
        self._lock = threading.Lock()

    def record(self, site: str, subject: str, error: BaseException) -> None:
        key = (site, subject)
        with self._lock:
            count = self._counts[key] = self._counts.get(key, 0) + 1
        if count & (count - 1) == 0:
            self._logger.warning(
                "%s: %s: %s: failed with %s (failure %d; later failures are logged at "
                "powers of two)",
                self._module,
                site,
                subject,
                type(error).__name__,
                count,
            )

    def items(self) -> tuple[tuple[tuple[str, str], int], ...]:
        with self._lock:
            return tuple(self._counts.items())

    def counts(self, *sites: str) -> dict[str, int]:
        single = len(sites) == 1
        return {
            (subject if single else f"{site}: {subject}"): count
            for (site, subject), count in self.items()
            if not sites or site in sites
        }


def subject_of(target: object) -> str:
    return type(target).__qualname__


@dataclass
class OperationAudit:
    run_id: str
    operation_id: str
    parent_operation_id: str | None
    agent_id: str | None
    node_id: str | None
    principal_id: str | None
    unrecorded: bool = False
    run_identity: str | None = None


_CURRENT_OPERATION: ContextVar[OperationAudit | None] = ContextVar(
    "agent_current_operation_audit", default=None
)


def current_operation_id() -> str | None:
    current = _CURRENT_OPERATION.get()
    return None if current is None else current.operation_id


def _trace_ids(value: object) -> tuple[str, str] | None:
    if (
        isinstance(value, tuple)
        and len(value) == 2
        and all(isinstance(part, str) and part for part in value)
    ):
        return (value[0], value[1])
    return None


@dataclass(frozen=True)
class _PolicyChange:
    order: int
    previous: str | None
    version: str
    at: datetime


class AuditEmitter:
    def __init__(
        self,
        *,
        sink: AuditSink | AsyncAuditSink | None,
        clock: Clock,
        fail_closed: bool,
        policy_version: str,
        observers: Sequence[EventObserver] = (),
        trace_link: TraceLink | None = None,
        principal_key: bytes | None = None,
    ) -> None:
        self._sink = sink
        self._principal_key = principal_key
        self._asynchronous = sink is not None and inspect.iscoroutinefunction(sink.append)
        self._deferred_policy_changes: deque[_PolicyChange] = deque()
        self._policy_queue_lock = threading.Lock()
        self._policy_changes_queued = 0
        self._policy_locks = PerLoop(asyncio.Lock)
        self._clock = clock
        self._fail_closed = fail_closed
        self._policy_version = policy_version
        self._policy_announced = False
        self._policy_unrecorded = False
        self._previous_policy_version: str | None = None
        self._observers = tuple(observers)
        self._trace_link = trace_link
        self._write_failures = 0
        self._failures = FailureTally(MODULE, __name__)

    def _identified(
        self, event_type: AuditEventType, run_id: str, attributes: dict[str, str]
    ) -> None:
        if RUN_IDENTITY_ATTRIBUTE in attributes or event_type is AuditEventType.RUN_STARTED:
            return
        current = _CURRENT_OPERATION.get()
        if current is not None and current.run_id == run_id and current.run_identity:
            attributes[RUN_IDENTITY_ATTRIBUTE] = current.run_identity

    @property
    def observer_failures(self) -> dict[str, int]:
        return self._failures.counts(OBSERVE_SITE)

    @property
    def trace_link_failures(self) -> dict[str, int]:
        return self._failures.counts(*TRACE_SITES)

    @property
    def recording(self) -> bool:
        return self._sink is not None

    @property
    def asynchronous(self) -> bool:
        return self._asynchronous

    @property
    def execution_guard(self) -> Callable[[Operation], Any]:
        return self.aauthorization_guard if self._asynchronous else self.authorization_guard

    @property
    def consumption_hook(self) -> Callable[[Operation], Any]:
        return self.aapproval_consumed if self._asynchronous else self.approval_consumed

    @property
    def transition_hook(self) -> Callable[[str, Route, EffectState], Any]:
        return self.aeffect_transitioned if self._asynchronous else self.effect_transitioned

    @property
    def fail_closed(self) -> bool:
        return self._fail_closed

    @property
    def write_failures(self) -> int:
        return self._write_failures

    @property
    def policy_version(self) -> str:
        return self._policy_version

    def _event(
        self,
        event_type: AuditEventType,
        run_id: str,
        operation_id: str | None,
        parent_operation_id: str | None,
        fields: Mapping[str, Any],
        at: datetime | None = None,
    ) -> AuditEvent:
        self._identified(event_type, run_id, fields["attributes"])
        principal = fields.get("principal_id")
        if self._principal_key is not None and principal is not None:
            fields = {
                **fields,
                "principal_id": principal_fingerprint(self._principal_key, principal),
            }
        ids = self._link(event_type, run_id, operation_id, parent_operation_id)
        return AuditEvent(
            event_id=new_id(),
            timestamp=at or self._clock(),
            event_type=event_type,
            run_id=run_id,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            trace_id=None if ids is None else ids[0],
            span_id=None if ids is None else ids[1],
            **fields,
        )

    def emit(
        self,
        event_type: AuditEventType,
        run_id: str,
        *,
        operation_id: str | None = None,
        parent_operation_id: str | None = None,
        agent_id: str | None = None,
        principal_id: str | None = None,
        node_id: str | None = None,
        target: str | None = None,
        decision: AuditDecision | None = None,
        reason_code: str | None = None,
        attributes: Mapping[str, str] | None = None,
        replayed: bool = False,
        policy_version: str | None = None,
    ) -> None:
        if self._asynchronous:
            raise AuditAsyncRequired(
                f"{MODULE}: emit: {event_type}: the audit sink is asynchronous and only "
                "the awaited path records to it"
            )
        if event_type is not AuditEventType.POLICY_CHANGED:
            self._require_policy_recorded(event_type, self._policy_recorded())
        event = self._event(
            event_type,
            run_id,
            operation_id,
            parent_operation_id,
            _fields(
                agent_id=agent_id,
                principal_id=principal_id,
                node_id=node_id,
                target=target,
                decision=decision,
                reason_code=reason_code,
                attributes=attributes,
                replayed=replayed,
                policy_version=policy_version or self._policy_version,
            ),
        )
        with self._observed(event):
            self._append(event)

    async def aemit(
        self,
        event_type: AuditEventType,
        run_id: str,
        *,
        operation_id: str | None = None,
        parent_operation_id: str | None = None,
        agent_id: str | None = None,
        principal_id: str | None = None,
        node_id: str | None = None,
        target: str | None = None,
        decision: AuditDecision | None = None,
        reason_code: str | None = None,
        attributes: Mapping[str, str] | None = None,
        replayed: bool = False,
        policy_version: str | None = None,
    ) -> None:
        if event_type is not AuditEventType.POLICY_CHANGED:
            self._require_policy_recorded(event_type, await self._apolicy_recorded())
        event = self._event(
            event_type,
            run_id,
            operation_id,
            parent_operation_id,
            _fields(
                agent_id=agent_id,
                principal_id=principal_id,
                node_id=node_id,
                target=target,
                decision=decision,
                reason_code=reason_code,
                attributes=attributes,
                replayed=replayed,
                policy_version=policy_version or self._policy_version,
            ),
        )
        with self._observed(event):
            await self._aappend(event)

    def _require_policy_recorded(self, event_type: AuditEventType, recorded: bool) -> None:
        if self._fail_closed and not recorded:
            raise AuditWriteFailed(
                f"{MODULE}: append: the policy change before {event_type} was not recorded"
            )

    @contextmanager
    def _observed(self, event: AuditEvent) -> Iterator[None]:
        try:
            yield
        except AuditWriteFailed:
            self._observe_unrecorded_end(event)
            raise
        self._observe(event)

    def _observe_unrecorded_end(self, event: AuditEvent) -> None:
        if event.event_type not in RUN_END_EVENTS:
            return
        attributes = {**event.attributes, UNRECORDED_ATTRIBUTE: "true"}
        self._observe(dataclasses.replace(event, attributes=attributes))

    def _observe(self, event: AuditEvent) -> None:
        for observer in self._observers:
            try:
                observer.observe(event)
            except Exception as error:  # noqa: BLE001 -- observer failures are recorded, never raised into the run
                self._failures.record(OBSERVE_SITE, subject_of(observer), error)

    @contextmanager
    def operation(self, audit: OperationAudit) -> Iterator[OperationAudit]:
        token = _CURRENT_OPERATION.set(audit)
        try:
            yield audit
        finally:
            _CURRENT_OPERATION.reset(token)

    @contextmanager
    def trace_scope(self, run_id: str, unit_id: str) -> Iterator[None]:
        scope: object = self._trace_link
        active: AbstractContextManager[object] | None = None
        if isinstance(scope, TraceScope):
            try:
                entered = scope.activate(run_id, unit_id)
                entered.__enter__()
                active = entered
            except Exception as error:  # noqa: BLE001 -- observer failures are recorded, never raised into the run
                self._failures.record(ACTIVATE_SITE, subject_of(scope), error)
        if active is None:
            yield
            return
        try:
            yield
        except BaseException as raised:
            self._deactivate(active, raised)
            raise
        self._deactivate(active, None)

    def _deactivate(
        self, active: AbstractContextManager[object], raised: BaseException | None
    ) -> None:
        try:
            if raised is None:
                active.__exit__(None, None, None)
            else:
                active.__exit__(type(raised), raised, raised.__traceback__)
        except Exception as error:  # noqa: BLE001 -- observer failures are recorded, never raised into the run
            if error is not raised:
                self._failures.record(ACTIVATE_SITE, subject_of(self._trace_link), error)

    def traced(self, adapter: Adapter) -> Adapter:
        link: object = self._trace_link
        if not isinstance(link, TraceScope | TraceExchange):
            return adapter

        async def call(content: bytes, operation: Operation) -> bytes:
            current = _CURRENT_OPERATION.get()
            if current is None:
                return await adapter(content, operation)
            with self.trace_scope(current.run_id, current.operation_id):
                try:
                    response = await adapter(content, operation)
                except Exception as error:
                    self._exchange(current, content, None, type(error).__name__)
                    raise
                self._exchange(current, content, response, None)
                return response

        return call

    def _exchange(
        self,
        current: OperationAudit,
        request: bytes,
        response: bytes | None,
        failure: str | None,
    ) -> None:
        link: object = self._trace_link
        if not isinstance(link, TraceExchange):
            return
        try:
            link.record_exchange(current.run_id, current.operation_id, request, response, failure)
        except Exception as error:  # noqa: BLE001 -- observer failures are recorded, never raised into the run
            self._failures.record(EXCHANGE_SITE, subject_of(link), error)

    def authorization_guard(self, operation: Operation) -> str | None:
        return self._record_operation(AuditEventType.OPERATION_AUTHORIZED, operation)

    async def aauthorization_guard(self, operation: Operation) -> str | None:
        return await self._arecord_operation(AuditEventType.OPERATION_AUTHORIZED, operation)

    def _policy_recorded(self) -> bool:
        return not self._policy_unrecorded or self._record_policy_change()

    async def _apolicy_recorded(self) -> bool:
        if self._deferred_policy_changes:
            return await self._arecord_policy_changes()
        return self._policy_recorded()

    def approval_consumed(self, operation: Operation) -> str | None:
        return self._record_operation(
            AuditEventType.APPROVAL_CONSUMED, operation, decision=Outcome.CONSUMED
        )

    async def aapproval_consumed(self, operation: Operation) -> str | None:
        return await self._arecord_operation(
            AuditEventType.APPROVAL_CONSUMED, operation, decision=Outcome.CONSUMED
        )

    def _transition_fields(
        self, effect_id: str, route: Route, state: EffectState
    ) -> tuple[OperationAudit | None, dict[str, Any]]:
        current = _CURRENT_OPERATION.get()
        return (
            current,
            {
                "run_id": RUNTIME_RUN_ID if current is None else current.run_id,
                "operation_id": None if current is None else current.operation_id,
                "parent_operation_id": None if current is None else current.parent_operation_id,
                "agent_id": None if current is None else current.agent_id,
                "principal_id": None if current is None else current.principal_id,
                "node_id": None if current is None else current.node_id,
                "target": route_text(route),
                "decision": state,
                "attributes": {"effect_id": effect_id},
            },
        )

    def effect_transitioned(self, effect_id: str, route: Route, state: EffectState) -> None:
        current, fields = self._transition_fields(effect_id, route, state)
        try:
            self.emit(AuditEventType.EFFECT_TRANSITIONED, **fields)
        except AuditWriteFailed:
            if not _tolerated(current, state):
                raise

    async def aeffect_transitioned(self, effect_id: str, route: Route, state: EffectState) -> None:
        current, fields = self._transition_fields(effect_id, route, state)
        try:
            await self.aemit(AuditEventType.EFFECT_TRANSITIONED, **fields)
        except AuditWriteFailed:
            if not _tolerated(current, state):
                raise

    def set_policy_version(self, policy_version: str) -> None:
        if self._policy_announced and policy_version == self._policy_version:
            return
        self._previous_policy_version = self._policy_version if self._policy_announced else None
        self._policy_version = policy_version
        self._policy_announced = True
        if self._asynchronous:
            with self._policy_queue_lock:
                self._policy_changes_queued += 1
                self._deferred_policy_changes.append(
                    _PolicyChange(
                        self._policy_changes_queued,
                        self._previous_policy_version,
                        policy_version,
                        self._clock(),
                    )
                )
            return
        self._record_policy_change()

    def _record_policy_change(self) -> bool:
        previous = self._previous_policy_version
        try:
            self.emit(
                AuditEventType.POLICY_CHANGED,
                RUNTIME_RUN_ID,
                target=POLICY_TARGET,
                attributes={} if previous is None else {"previous_policy_version": previous},
            )
        except AuditWriteFailed:
            self._policy_unrecorded = True
            return False
        self._policy_unrecorded = False
        return True

    async def _arecord_policy_changes(self) -> bool:
        async with self._policy_locks.get():
            while (change := self._take_policy_change()) is not None:
                try:
                    event = self._policy_event(change)
                    await self._aappend(event)
                except AuditWriteFailed:
                    self._requeue_policy_change(change)
                    self._policy_unrecorded = True
                    return False
                except BaseException:
                    self._requeue_policy_change(change)
                    raise
                self._observe(event)
            self._policy_unrecorded = False
            return True

    def _policy_event(self, change: _PolicyChange) -> AuditEvent:
        previous = change.previous
        return self._event(
            AuditEventType.POLICY_CHANGED,
            RUNTIME_RUN_ID,
            None,
            None,
            _fields(
                target=POLICY_TARGET,
                attributes={} if previous is None else {"previous_policy_version": previous},
                policy_version=change.version,
            ),
            change.at,
        )

    def _take_policy_change(self) -> _PolicyChange | None:
        with self._policy_queue_lock:
            if not self._deferred_policy_changes:
                return None
            return self._deferred_policy_changes.popleft()

    def _requeue_policy_change(self, change: _PolicyChange) -> None:
        with self._policy_queue_lock:
            bisect.insort(self._deferred_policy_changes, change, key=lambda queued: queued.order)

    def _operation_fields(
        self, operation: Operation, decision: AuditDecision | None
    ) -> tuple[str, dict[str, Any]]:
        current = _CURRENT_OPERATION.get()
        unit = current if current and current.operation_id == operation.operation_id else None
        return (unit.run_id if unit is not None else operation.run_id) or RUNTIME_RUN_ID, {
            "operation_id": operation.operation_id or None,
            "parent_operation_id": operation.parent_operation_id,
            "agent_id": None if unit is None else unit.agent_id,
            "principal_id": operation.principal.requester.id,
            "node_id": None if unit is None else unit.node_id,
            "target": route_text(operation.route),
            "decision": decision,
        }

    def _record_operation(
        self,
        event_type: AuditEventType,
        operation: Operation,
        decision: AuditDecision | None = None,
    ) -> str | None:
        run_id, fields = self._operation_fields(operation, decision)
        try:
            self.emit(event_type, run_id, **fields)
        except AuditWriteFailed:
            return AUDIT_UNAVAILABLE
        return None

    async def _arecord_operation(
        self,
        event_type: AuditEventType,
        operation: Operation,
        decision: AuditDecision | None = None,
    ) -> str | None:
        run_id, fields = self._operation_fields(operation, decision)
        try:
            await self.aemit(event_type, run_id, **fields)
        except AuditWriteFailed:
            return AUDIT_UNAVAILABLE
        return None

    def _append(self, event: AuditEvent) -> None:
        sink = self._sink
        if sink is None:
            return
        try:
            outcome = sink.append(event)
        except Exception as error:  # noqa: BLE001 -- a failed write goes to the audit failure policy
            self._write_failed(event, error)
            return
        if inspect.isawaitable(outcome):
            if inspect.iscoroutine(outcome):
                outcome.close()
            self._write_failed(
                event,
                TypeError(
                    f"{MODULE}: append: {type(sink).__name__}.append returned an awaitable "
                    "to a synchronous caller, so the event was not written; declare it "
                    "'async def append' so the runtime awaits it"
                ),
            )

    async def _aappend(self, event: AuditEvent) -> None:
        sink = self._sink
        if sink is None:
            return
        try:
            outcome = sink.append(event)
            if inspect.isawaitable(outcome):
                await outcome
        except Exception as error:  # noqa: BLE001 -- a failed write goes to the audit failure policy
            self._write_failed(event, error)

    async def aclose(self) -> None:
        sink = self._sink
        closing = getattr(sink, "aclose", None)
        if callable(closing):
            await closing()
            return
        closing = getattr(sink, "close", None)
        if callable(closing):
            closed = closing()
            if inspect.isawaitable(closed):
                await closed

    def _write_failed(self, event: AuditEvent, error: Exception) -> None:
        self._write_failures += 1
        if self._fail_closed:
            raise AuditWriteFailed(
                f"{MODULE}: append: the audit sink did not record {event.event_type}"
            ) from error

    def _link(
        self,
        event_type: AuditEventType,
        run_id: str,
        operation_id: str | None,
        parent_operation_id: str | None,
    ) -> tuple[str, str] | None:
        link = self._trace_link
        if link is None or run_id == RUNTIME_RUN_ID:
            return None
        try:
            if event_type in RUN_EVENTS:
                return _trace_ids(link.link(run_id, run_id, None))
            if operation_id is not None:
                return _trace_ids(link.link(run_id, operation_id, parent_operation_id or run_id))
            if parent_operation_id is not None:
                return _trace_ids(link.link(run_id, parent_operation_id, run_id))
            return _trace_ids(link.link(run_id, run_id, None))
        except Exception as error:  # noqa: BLE001 -- observer failures are recorded, never raised into the run
            self._failures.record(LINK_SITE, subject_of(link), error)
            return None


def _tolerated(current: OperationAudit | None, state: EffectState) -> bool:
    """Marks the operation unrecorded when a transition after dispatch was not written."""
    if current is None or state in PRE_DISPATCH_TRANSITIONS:
        return False
    current.unrecorded = True
    return True


def principal_fingerprint(key: bytes, principal_id: str) -> str:
    """A keyed fingerprint that links one requester's records without holding the id itself."""
    tag = hmac_tag(key, canonical_bytes([PRINCIPAL_FINGERPRINT_LABEL, principal_id]))
    return f"{PRINCIPAL_FINGERPRINT_PREFIX}{tag[:PRINCIPAL_FINGERPRINT_HEX]}"


def _fields(
    *,
    policy_version: str,
    agent_id: str | None = None,
    principal_id: str | None = None,
    node_id: str | None = None,
    target: str | None = None,
    decision: AuditDecision | None = None,
    reason_code: str | None = None,
    attributes: Mapping[str, str] | None = None,
    replayed: bool = False,
) -> dict[str, Any]:
    return {
        "agent_id": agent_id,
        "principal_id": principal_id,
        "node_id": node_id,
        "target": target,
        "policy_version": policy_version,
        "decision": None if decision is None else decision.value,
        "reason_code": reason_code,
        "replayed": replayed,
        "attributes": dict(attributes or {}),
    }


__all__ = [
    "principal_fingerprint",
    "AUDIT_UNAVAILABLE",
    "AuditAsyncRequired",
    "AuditDecision",
    "AuditEmitter",
    "AuditWriteFailed",
    "FailureTally",
    "OperationAudit",
    "Outcome",
    "RUNTIME_RUN_ID",
    "RUN_END_EVENTS",
    "RUN_IDENTITY_ATTRIBUTE",
    "UNRECORDED_ATTRIBUTE",
    "current_operation_id",
]
