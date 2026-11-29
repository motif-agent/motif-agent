import logging
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from motif.agent.core.audit import (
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
PRE_DISPATCH_TRANSITIONS = frozenset({EffectState.INTENT_RECORDED, EffectState.AUTHORIZED})


class AuditWriteFailed(SdkError, AuditUnavailable): ...


@dataclass
class OperationAudit:
    run_id: str
    operation_id: str
    parent_operation_id: str | None
    agent_id: str | None
    node_id: str | None
    principal_id: str | None
    unrecorded: bool = False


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
        sink: AuditSink | None,
        clock: Clock,
        fail_closed: bool,
        policy_version: str,
        observers: Sequence[EventObserver] = (),
        trace_link: TraceLink | None = None,
    ) -> None:
        self._sink = sink
        self._clock = clock
        self._fail_closed = fail_closed
        self._policy_version = policy_version
        self._policy_announced = False
        self._policy_unrecorded = False
        self._previous_policy_version: str | None = None
        self._observers = tuple(observers)
        self._trace_link = trace_link
        self._write_failures = 0

    @property
    def recording(self) -> bool:
        return self._sink is not None

    @property
    def fail_closed(self) -> bool:
        return self._fail_closed

    @property
    def write_failures(self) -> int:
        return self._write_failures

    @property
    def policy_version(self) -> str:
        return self._policy_version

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
        ids = self._link(event_type, run_id, operation_id, parent_operation_id)
        event = AuditEvent(
            event_id=uuid.uuid4().hex,
            timestamp=self._clock(),
            event_type=event_type,
            run_id=run_id,
            agent_id=agent_id,
            principal_id=principal_id,
            node_id=node_id,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            target=target,
            policy_version=policy_version or self._policy_version,
            decision=decision,
            reason_code=reason_code,
            trace_id=None if ids is None else ids[0],
            span_id=None if ids is None else ids[1],
            replayed=replayed,
            attributes=dict(attributes or {}),
        )
        self._append(event)
        for observer in self._observers:
            try:
                observer.observe(event)
            except Exception:
                logging.getLogger(__name__).warning(
                    "sdk/audit.py: emit: audit observer failed", exc_info=True
                )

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
        with ExitStack() as active:
            if isinstance(scope, TraceScope):
                try:
                    active.enter_context(scope.activate(run_id, unit_id))
                except Exception:
                    logging.getLogger(__name__).warning(
                        "sdk/audit.py: trace_scope: trace activation failed", exc_info=True
                    )
            yield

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
        except Exception:
            logging.getLogger(__name__).warning(
                "sdk/audit.py: exchange: trace exchange recording failed", exc_info=True
            )

    def authorization_guard(self, operation: Operation) -> str | None:
        if self._fail_closed and self._policy_unrecorded and not self._record_policy_change():
            return AUDIT_UNAVAILABLE
        return self._record_operation(AuditEventType.OPERATION_AUTHORIZED, operation)

    def approval_consumed(self, operation: Operation) -> str | None:
        return self._record_operation(
            AuditEventType.APPROVAL_CONSUMED, operation, decision="consumed"
        )

    def effect_transitioned(self, effect_id: str, route: Route, state: EffectState) -> None:
        current = _CURRENT_OPERATION.get()
        try:
            self.emit(
                AuditEventType.EFFECT_TRANSITIONED,
                RUNTIME_RUN_ID if current is None else current.run_id,
                operation_id=None if current is None else current.operation_id,
                parent_operation_id=None if current is None else current.parent_operation_id,
                agent_id=None if current is None else current.agent_id,
                principal_id=None if current is None else current.principal_id,
                node_id=None if current is None else current.node_id,
                target=route_text(route),
                decision=state.value,
                attributes={"effect_id": effect_id},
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

    def _record_operation(
        self, event_type: AuditEventType, operation: Operation, decision: str | None = None
    ) -> str | None:
        current = _CURRENT_OPERATION.get()
        unit = current if current and current.operation_id == operation.operation_id else None
        try:
            self.emit(
                event_type,
                (unit.run_id if unit is not None else operation.run_id) or RUNTIME_RUN_ID,
                operation_id=operation.operation_id or None,
                parent_operation_id=operation.parent_operation_id,
                agent_id=None if unit is None else unit.agent_id,
                principal_id=operation.principal.requester.id,
                node_id=None if unit is None else unit.node_id,
                target=route_text(operation.route),
                decision=decision,
            )
        except AuditWriteFailed:
            return AUDIT_UNAVAILABLE
        return None

    def _append(self, event: AuditEvent) -> None:
        if self._sink is None:
            return
        try:
            self._sink.append(event)
        except Exception as error:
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
        except Exception:
            logging.getLogger(__name__).warning(
                "sdk/audit.py: link: trace link failed", exc_info=True
            )
            return None
