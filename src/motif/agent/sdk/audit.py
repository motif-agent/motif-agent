import asyncio
import inspect
import logging
import threading
import uuid
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any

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
from motif.agent.core.clock import Clock
from motif.agent.core.effects import EffectState
from motif.agent.core.kernel import Adapter, Operation, Route
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.nodes import route_text

AUDIT_UNAVAILABLE = "audit_unavailable"
RUNTIME_RUN_ID = "runtime"
RUN_IDENTITY_ATTRIBUTE = "run_identity"
POLICY_TARGET = "policy"
RUN_EVENTS = frozenset(
    {AuditEventType.RUN_STARTED, AuditEventType.RUN_COMPLETED, AuditEventType.RUN_FAILED}
)
RUN_END_EVENTS = frozenset({AuditEventType.RUN_COMPLETED, AuditEventType.RUN_FAILED})
MAX_TRACKED_RUNS = 65536
PRE_DISPATCH_TRANSITIONS = frozenset({EffectState.INTENT_RECORDED, EffectState.AUTHORIZED})
MAX_CONTEXT_RUNS = 32
OBSERVE_SITE = "observe"
LINK_SITE = "link"
ACTIVATE_SITE = "activate"
EXCHANGE_SITE = "record_exchange"
TRACE_SITES = (LINK_SITE, ACTIVATE_SITE, EXCHANGE_SITE)


class AuditWriteFailed(SdkError, AuditUnavailable): ...


class AuditAsyncRequired(SdkError): ...


class FailureTally:
    def __init__(self, module: str, logger: str) -> None:
        self._module = module
        self._logger = logging.getLogger(logger)
        self._counts: dict[tuple[str, str], int] = {}
        self._kinds: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()

    def record(self, site: str, subject: str, error: BaseException) -> None:
        key = (site, subject)
        kind = type(error).__name__
        with self._lock:
            count = self._counts[key] = self._counts.get(key, 0) + 1
            self._kinds[key] = kind
        if count & (count - 1) == 0:
            self._logger.warning(
                "%s: %s: %s: failed with %s (failure %d; later failures are logged at "
                "powers of two)",
                self._module,
                site,
                subject,
                kind,
                count,
            )

    def items(self) -> tuple[tuple[tuple[str, str], int], ...]:
        with self._lock:
            return tuple(self._counts.items())

    def kind_items(self) -> tuple[tuple[tuple[str, str], str], ...]:
        with self._lock:
            return tuple(self._kinds.items())

    def counts(self, *sites: str) -> dict[str, int]:
        with self._lock:
            return self._merged(self._counts, sites)

    def kinds(self, *sites: str) -> dict[str, str]:
        with self._lock:
            return self._merged(self._kinds, sites)

    def _merged[V](self, held: Mapping[tuple[str, str], V], sites: tuple[str, ...]) -> dict[str, V]:
        single = len(sites) == 1
        return {
            (subject if single else f"{site}: {subject}"): value
            for (site, subject), value in held.items()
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


_RUN_TRAIL: ContextVar[tuple[tuple[object, str, str], ...]] = ContextVar(
    "agent_audit_run_trail", default=()
)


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
    ) -> None:
        self._sink = sink
        self._asynchronous = sink is not None and inspect.iscoroutinefunction(sink.append)
        self._deferred_policy_changes: deque[tuple[str | None, datetime]] = deque()
        self._policy_lock = asyncio.Lock()
        self._clock = clock
        self._fail_closed = fail_closed
        self._policy_version = policy_version
        self._policy_announced = False
        self._policy_unrecorded = False
        self._previous_policy_version: str | None = None
        self._observers = tuple(observers)
        self._trace_link = trace_link
        self._write_failures = 0
        self._run_identities: dict[str, str] = {}
        self._trail_owner = object()
        self._failures = FailureTally("sdk/audit.py", __name__)

    def _identified(
        self, event_type: AuditEventType, run_id: str, attributes: dict[str, str]
    ) -> None:
        if RUN_IDENTITY_ATTRIBUTE in attributes or event_type is AuditEventType.RUN_STARTED:
            return
        current = _CURRENT_OPERATION.get()
        if current is not None and current.run_id == run_id and current.run_identity:
            attributes[RUN_IDENTITY_ATTRIBUTE] = current.run_identity
            return
        held = self._run_identities.get(run_id)
        local = self._local_identity(run_id)
        if local is None:
            chosen = held
        elif held is None or held == local:
            chosen = local
        else:
            return
        if chosen is not None:
            attributes[RUN_IDENTITY_ATTRIBUTE] = chosen

    def _local_identity(self, run_id: str) -> str | None:
        owner = self._trail_owner
        for holder, held_run, identity in _RUN_TRAIL.get():
            if holder is owner and held_run == run_id:
                return identity
        return None

    def _without_local(self, run_id: str) -> tuple[tuple[object, str, str], ...]:
        owner = self._trail_owner
        return tuple(
            entry for entry in _RUN_TRAIL.get() if entry[0] is not owner or entry[1] != run_id
        )

    def _track_run(self, event: AuditEvent) -> None:
        identity = event.attributes.get(RUN_IDENTITY_ATTRIBUTE)
        if event.event_type is not AuditEventType.RUN_STARTED or identity is None:
            return
        tracked = self._run_identities
        tracked.pop(event.run_id, None)
        tracked[event.run_id] = identity
        while len(tracked) > MAX_TRACKED_RUNS:
            del tracked[next(iter(tracked))]
        entry = (self._trail_owner, event.run_id, identity)
        _RUN_TRAIL.set((*self._without_local(event.run_id), entry)[-MAX_CONTEXT_RUNS:])

    def _untrack_run(self, event: AuditEvent) -> None:
        if event.event_type not in RUN_END_EVENTS:
            return
        identity = event.attributes.get(RUN_IDENTITY_ATTRIBUTE)
        if self._run_identities.get(event.run_id) == identity:
            self._run_identities.pop(event.run_id, None)
        if self._local_identity(event.run_id) == identity:
            _RUN_TRAIL.set(self._without_local(event.run_id))

    @property
    def observer_failures(self) -> dict[str, int]:
        return self._failures.counts(OBSERVE_SITE)

    @property
    def observer_failure_types(self) -> dict[str, str]:
        return self._failures.kinds(OBSERVE_SITE)

    @property
    def trace_link_failures(self) -> dict[str, int]:
        return self._failures.counts(*TRACE_SITES)

    @property
    def trace_link_failure_types(self) -> dict[str, str]:
        return self._failures.kinds(*TRACE_SITES)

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
        ids = self._link(event_type, run_id, operation_id, parent_operation_id)
        return AuditEvent(
            event_id=uuid.uuid4().hex,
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
        decision: str | None = None,
        reason_code: str | None = None,
        attributes: Mapping[str, str] | None = None,
        replayed: bool = False,
        policy_version: str | None = None,
    ) -> None:
        if self._asynchronous:
            raise AuditAsyncRequired(
                f"sdk/audit.py: emit: {event_type}: the audit sink is asynchronous and only "
                "the awaited path records to it"
            )
        event = self._event(
            event_type,
            run_id,
            operation_id,
            parent_operation_id,
            _fields(
                agent_id,
                principal_id,
                node_id,
                target,
                decision,
                reason_code,
                attributes,
                replayed,
                policy_version or self._policy_version,
            ),
        )
        try:
            self._append(event)
        finally:
            self._untrack_run(event)
        self._track_run(event)
        self._observe(event)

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
        decision: str | None = None,
        reason_code: str | None = None,
        attributes: Mapping[str, str] | None = None,
        replayed: bool = False,
        policy_version: str | None = None,
    ) -> None:
        if self._deferred_policy_changes and event_type is not AuditEventType.POLICY_CHANGED:
            await self._arecord_policy_changes()
        event = self._event(
            event_type,
            run_id,
            operation_id,
            parent_operation_id,
            _fields(
                agent_id,
                principal_id,
                node_id,
                target,
                decision,
                reason_code,
                attributes,
                replayed,
                policy_version or self._policy_version,
            ),
        )
        try:
            await self._aappend(event)
        finally:
            self._untrack_run(event)
        self._track_run(event)
        self._observe(event)

    def _observe(self, event: AuditEvent) -> None:
        for observer in self._observers:
            try:
                observer.observe(event)
            except Exception as error:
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
        scope = self._trace_link
        active: AbstractContextManager[object] | None = None
        if isinstance(scope, TraceScope):
            try:
                entered = scope.activate(run_id, unit_id)
                entered.__enter__()
                active = entered
            except Exception as error:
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
        except Exception as error:
            if error is not raised:
                self._failures.record(ACTIVATE_SITE, subject_of(self._trace_link), error)

    def traced(self, adapter: Adapter) -> Adapter:
        link = self._trace_link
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
        link = self._trace_link
        if not isinstance(link, TraceExchange):
            return
        try:
            link.record_exchange(current.run_id, current.operation_id, request, response, failure)
        except Exception as error:
            self._failures.record(EXCHANGE_SITE, subject_of(link), error)

    def authorization_guard(self, operation: Operation) -> str | None:
        if self._fail_closed and self._policy_unrecorded and not self._record_policy_change():
            return AUDIT_UNAVAILABLE
        return self._record_operation(AuditEventType.OPERATION_AUTHORIZED, operation)

    async def aauthorization_guard(self, operation: Operation) -> str | None:
        if self._fail_closed and (self._policy_unrecorded or self._deferred_policy_changes):
            if not await self._arecord_policy_changes():
                return AUDIT_UNAVAILABLE
        return await self._arecord_operation(AuditEventType.OPERATION_AUTHORIZED, operation)

    def approval_consumed(self, operation: Operation) -> str | None:
        return self._record_operation(
            AuditEventType.APPROVAL_CONSUMED, operation, decision="consumed"
        )

    async def aapproval_consumed(self, operation: Operation) -> str | None:
        return await self._arecord_operation(
            AuditEventType.APPROVAL_CONSUMED, operation, decision="consumed"
        )

    def _transition_fields(
        self, effect_id: str, route: Route, state: EffectState
    ) -> tuple[OperationAudit | None, dict[str, Any]]:
        current = _CURRENT_OPERATION.get()
        return current, {
            "operation_id": None if current is None else current.operation_id,
            "parent_operation_id": None if current is None else current.parent_operation_id,
            "agent_id": None if current is None else current.agent_id,
            "principal_id": None if current is None else current.principal_id,
            "node_id": None if current is None else current.node_id,
            "target": route_text(route),
            "decision": state.value,
            "attributes": {"effect_id": effect_id},
        }

    def effect_transitioned(self, effect_id: str, route: Route, state: EffectState) -> None:
        current, fields = self._transition_fields(effect_id, route, state)
        try:
            self.emit(
                AuditEventType.EFFECT_TRANSITIONED,
                RUNTIME_RUN_ID if current is None else current.run_id,
                **fields,
            )
        except AuditWriteFailed:
            if current is None or state in PRE_DISPATCH_TRANSITIONS:
                raise
            current.unrecorded = True

    async def aeffect_transitioned(self, effect_id: str, route: Route, state: EffectState) -> None:
        current, fields = self._transition_fields(effect_id, route, state)
        try:
            await self.aemit(
                AuditEventType.EFFECT_TRANSITIONED,
                RUNTIME_RUN_ID if current is None else current.run_id,
                **fields,
            )
        except AuditWriteFailed:
            if current is None or state in PRE_DISPATCH_TRANSITIONS:
                raise
            current.unrecorded = True

    def set_policy_version(self, policy_version: str) -> None:
        if self._policy_announced and policy_version == self._policy_version:
            return
        self._previous_policy_version = self._policy_version if self._policy_announced else None
        self._policy_version = policy_version
        self._policy_announced = True
        if self._asynchronous:
            self._deferred_policy_changes.append((self._previous_policy_version, self._clock()))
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
        async with self._policy_lock:
            while self._deferred_policy_changes:
                previous, at = self._deferred_policy_changes[0]
                event = self._event(
                    AuditEventType.POLICY_CHANGED,
                    RUNTIME_RUN_ID,
                    None,
                    None,
                    _fields(
                        None,
                        None,
                        None,
                        POLICY_TARGET,
                        None,
                        None,
                        {} if previous is None else {"previous_policy_version": previous},
                        False,
                        self._policy_version,
                    ),
                    at,
                )
                try:
                    await self._aappend(event)
                except AuditWriteFailed:
                    self._policy_unrecorded = True
                    return False
                self._deferred_policy_changes.popleft()
                self._observe(event)
            self._policy_unrecorded = False
            return True

    def _operation_fields(
        self, operation: Operation, decision: str | None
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
        self, event_type: AuditEventType, operation: Operation, decision: str | None = None
    ) -> str | None:
        run_id, fields = self._operation_fields(operation, decision)
        try:
            self.emit(event_type, run_id, **fields)
        except AuditWriteFailed:
            return AUDIT_UNAVAILABLE
        return None

    async def _arecord_operation(
        self, event_type: AuditEventType, operation: Operation, decision: str | None = None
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
            sink.append(event)
        except Exception as error:
            self._write_failed(event, error)

    async def _aappend(self, event: AuditEvent) -> None:
        sink = self._sink
        if sink is None:
            return
        try:
            outcome = sink.append(event)
            if inspect.isawaitable(outcome):
                await outcome
        except Exception as error:
            self._write_failed(event, error)

    def _write_failed(self, event: AuditEvent, error: Exception) -> None:
        self._write_failures += 1
        if self._fail_closed:
            raise AuditWriteFailed(
                f"sdk/audit.py: append: the audit sink did not record {event.event_type}"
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
        except Exception as error:
            self._failures.record(LINK_SITE, subject_of(link), error)
            return None


def _fields(
    agent_id: str | None,
    principal_id: str | None,
    node_id: str | None,
    target: str | None,
    decision: str | None,
    reason_code: str | None,
    attributes: Mapping[str, str] | None,
    replayed: bool,
    policy_version: str,
) -> dict[str, Any]:
    return {
        "agent_id": agent_id,
        "principal_id": principal_id,
        "node_id": node_id,
        "target": target,
        "policy_version": policy_version,
        "decision": decision,
        "reason_code": reason_code,
        "replayed": replayed,
        "attributes": dict(attributes or {}),
    }
