from collections.abc import Sequence
from typing import Any

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk import Snapshot, Verdict, VerificationResult, node_spec_of, verifier


class Recorded:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)

    def of(self, event_type: AuditEventType, run_id: str | None = None) -> list[AuditEvent]:
        return [
            e
            for e in self.events
            if e.event_type is event_type and (run_id is None or e.run_id == run_id)
        ]

    def denials(self) -> list[AuditEvent]:
        return self.of(AuditEventType.OPERATION_DENIED)


def node_id(function: Any) -> str:
    spec = node_spec_of(function)
    assert spec is not None
    return spec.node_id


async def echo(request: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True}


def counting(dimension: str, calls: list[str], verdict: Verdict = Verdict.PASS) -> Any:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        calls.append(dimension)
        return VerificationResult(verdict)

    return verifier(dimension, verifier_id=dimension.replace(".", "-"))(check)
