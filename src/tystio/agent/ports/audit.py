from contextlib import AbstractContextManager
from typing import Protocol, runtime_checkable

from tystio.agent.kernel.audit import (
    AuditEvent,
)

MODULE = "ports/audit.py"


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
    "AuditSink",
    "EventObserver",
    "TraceExchange",
    "TraceLink",
    "TraceScope",
]
