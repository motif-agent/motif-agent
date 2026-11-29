from typing import Any

from motif.agent.core.audit import AuditEvent, AuditEventType


class Scripted:
    def __init__(self, *responses: Any) -> None:
        if not responses:
            raise ValueError("sdk/testing.py: responses: at least one response is required")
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
