from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from motif.agent.core.assurance.receipt import VerificationCalls, VerificationResult, Verifier
from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.core.digest import snapshot_of
from motif.agent.sdk.execution.context import Context
from motif.agent.sdk.execution.runtime import Runtime

MODULE = "sdk/testing.py"


class Scripted:
    def __init__(self, *responses: Any) -> None:
        if not responses:
            raise ValueError(f"{MODULE}: responses: at least one response is required")
        self._remaining = list(responses)
        self.requests: list[Any] = []

    async def __call__(self, request: Any) -> Any:
        self.requests.append(request)
        if len(self._remaining) == 1:
            return self._remaining[0]
        return self._remaining.pop(0)


class RecordedEvents:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def observe(self, event: AuditEvent) -> None:
        self.events.append(event)

    def types(self) -> list[AuditEventType]:
        return [event.event_type for event in self.events]


@asynccontextmanager
async def running(*providers: Any, name: str = "test", **options: Any) -> AsyncIterator[Context]:
    """Opens one run of ``Runtime.development(providers=..., **options)``."""
    runtime = Runtime.development(providers=list(providers), **options)
    async with runtime.run(name) as ctx:
        yield ctx


class _NoCalls:
    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError(f"{MODULE}: calls: the verifier invoked {resource}.{action}")

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError(f"{MODULE}: calls: the verifier looked up {resource}.{action}")


async def verified(
    verifier: Verifier,
    subject: Any,
    evidence: Sequence[Any] = (),
    *,
    calls: VerificationCalls | None = None,
) -> VerificationResult:
    """Verifies snapshots; a call out fails unless ``calls`` is given; a bare Verdict is wrapped."""
    result = await verifier.verify(
        _NoCalls() if calls is None else calls,
        snapshot_of(subject),
        tuple(snapshot_of(item) for item in evidence),
    )
    return result if isinstance(result, VerificationResult) else VerificationResult(result)


__all__ = ["RecordedEvents", "Scripted", "running", "verified"]
