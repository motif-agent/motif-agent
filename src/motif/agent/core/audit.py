from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from motif.agent.core.checks import require_nonempty_text

MODULE = "core/audit.py"

AUDIT_SCHEMA_VERSION = "1"


class AuditEventType(StrEnum):
    RUN_STARTED = "run.started"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    BLOCK_STARTED = "block.started"
    BLOCK_COMPLETED = "block.completed"
    BLOCK_FAILED = "block.failed"
    OPERATION_AUTHORIZED = "operation.authorized"
    OPERATION_DENIED = "operation.denied"
    OPERATION_COMPLETED = "operation.completed"
    OPERATION_FAILED = "operation.failed"
    VERIFICATION_COMPLETED = "verification.completed"
    RELEASE_DECIDED = "release.decided"
    APPROVAL_CONSUMED = "approval.consumed"
    EFFECT_TRANSITIONED = "effect.transitioned"
    POLICY_CHANGED = "policy.changed"


class AuditUnavailable(Exception): ...


class AuditRecordInvalid(ValueError): ...


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    timestamp: datetime
    event_type: AuditEventType
    run_id: str
    agent_id: str | None = None
    principal_id: str | None = None
    node_id: str | None = None
    operation_id: str | None = None
    parent_operation_id: str | None = None
    target: str | None = None
    policy_version: str | None = None
    decision: str | None = None
    reason_code: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    replayed: bool = False
    attributes: Mapping[str, str] = field(default_factory=dict)
    schema_version: str = AUDIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "event_id", self.event_id)
        require_nonempty_text(MODULE, "run_id", self.run_id)
        if self.timestamp.tzinfo is None:
            raise AuditRecordInvalid(f"{MODULE}: timestamp: must be timezone aware")
        if any(not isinstance(v, str) for v in self.attributes.values()):
            raise AuditRecordInvalid(f"{MODULE}: attributes: values must be str")
        texts = [
            self.event_id,
            self.run_id,
            *(getattr(self, name) or "" for name in _OPTIONAL_TEXT_FIELDS),
            *self.attributes.keys(),
            *self.attributes.values(),
        ]
        for text in texts:
            try:
                text.encode("utf-8")
            except UnicodeEncodeError:
                raise AuditRecordInvalid(
                    f"{MODULE}: text: a field is not valid UTF-8 (lone surrogate)"
                ) from None


_OPTIONAL_TEXT_FIELDS = (
    "agent_id",
    "principal_id",
    "node_id",
    "operation_id",
    "parent_operation_id",
    "target",
    "policy_version",
    "decision",
    "reason_code",
    "trace_id",
    "span_id",
)


def audit_record(event: AuditEvent) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": event.schema_version,
        "event_id": event.event_id,
        "timestamp": event.timestamp.astimezone(UTC).isoformat(),
        "event_type": str(event.event_type),
        "run_id": event.run_id,
    }
    for name in _OPTIONAL_TEXT_FIELDS:
        record[name] = getattr(event, name)
    record["replayed"] = event.replayed
    record["attributes"] = dict(sorted(event.attributes.items()))
    return record


def _optional_text(record: Mapping[str, Any], name: str) -> str | None:
    value = record.get(name)
    if value is None or isinstance(value, str):
        return value
    raise AuditRecordInvalid(f"{MODULE}: {name}: must be str or null")


def _required_text(record: Mapping[str, Any], name: str) -> str:
    value = record.get(name)
    return require_nonempty_text(MODULE, name, value, error=AuditRecordInvalid)


def audit_event_from_record(record: Mapping[str, Any]) -> AuditEvent:
    try:
        event_type = AuditEventType(_required_text(record, "event_type"))
        timestamp = datetime.fromisoformat(_required_text(record, "timestamp"))
    except ValueError as error:
        raise AuditRecordInvalid(f"{MODULE}: record: {error}") from error
    attributes = record.get("attributes", {})
    if not isinstance(attributes, Mapping):
        raise AuditRecordInvalid(f"{MODULE}: attributes: must be an object")
    replayed = record.get("replayed", False)
    if not isinstance(replayed, bool):
        raise AuditRecordInvalid(f"{MODULE}: replayed: must be bool")
    optional = {name: _optional_text(record, name) for name in _OPTIONAL_TEXT_FIELDS}
    return AuditEvent(
        event_id=_required_text(record, "event_id"),
        timestamp=timestamp,
        event_type=event_type,
        run_id=_required_text(record, "run_id"),
        replayed=replayed,
        attributes={str(k): v for k, v in attributes.items()},
        schema_version=_required_text(record, "schema_version"),
        **optional,
    )


class AuditSink(Protocol):
    def append(self, event: AuditEvent) -> None: ...


class AsyncAuditSink(Protocol):
    async def append(self, event: AuditEvent) -> None: ...


class EventObserver(Protocol):
    def observe(self, event: AuditEvent) -> None: ...


class TraceLink(Protocol):
    def link(
        self, run_id: str, operation_id: str, parent_operation_id: str | None
    ) -> tuple[str, str] | None: ...


@runtime_checkable
class TraceScope(Protocol):
    def activate(self, run_id: str, operation_id: str) -> AbstractContextManager[object]: ...


@runtime_checkable
class TraceExchange(Protocol):
    def record_exchange(
        self,
        run_id: str,
        operation_id: str,
        request: bytes,
        response: bytes | None,
        *,
        failure: str | None,
    ) -> None: ...


__all__ = [
    "AsyncAuditSink",
    "AuditEvent",
    "AuditEventType",
    "AuditRecordInvalid",
    "AuditSink",
    "AuditUnavailable",
    "EventObserver",
    "TraceExchange",
    "TraceLink",
    "TraceScope",
    "audit_event_from_record",
    "audit_record",
]
