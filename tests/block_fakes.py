"""Small fakes shared by the standard-block tests (not collected: no test_ prefix)."""

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from typing import Any, cast

from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.core.digest import snapshot_of
from motif.agent.sdk import AuditEvent, AuditEventType, Context, Runtime, VerificationResult


@dataclass
class ScriptedModel:
    """A model provider that answers from a script and records every request.

    Each call takes the next scripted response; the last one repeats. A scripted
    exception is raised instead of answered.
    """

    name: str
    responses: Sequence[Any]
    requests: list[ModelRequest] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.responses:
            raise ValueError("block_fakes: responses: script at least one response")

    async def complete(self, request: ModelRequest) -> Mapping[str, Any]:
        answer = self.responses[min(len(self.requests), len(self.responses) - 1)]
        self.requests.append(request)
        if isinstance(answer, BaseException):
            raise answer
        return cast(Mapping[str, Any], answer)

    @property
    def provider(self) -> ModelProvider:
        return ModelProvider(self.name, self.complete)

    @property
    def calls(self) -> int:
        return len(self.requests)


def plain(requests: Sequence[ModelRequest]) -> list[ModelRequest]:
    return [replace(request, response_schema=None) for request in requests]


def plain_asked(asked: Sequence[tuple[str, str, str, Any]]) -> list[tuple[str, str, str, Any]]:
    return [
        (
            kind,
            resource,
            action,
            {key: item for key, item in value.items() if key != "response_schema"}
            if isinstance(value, dict)
            else value,
        )
        for kind, resource, action, value in asked
    ]


def scripted(*responses: Any, name: str = "model") -> ScriptedModel:
    return ScriptedModel(name, responses)


@dataclass
class EventLog:
    events: list[AuditEvent] = field(default_factory=list)

    def observe(self, event: AuditEvent) -> None:
        self.events.append(event)

    def of(self, event_type: AuditEventType) -> list[AuditEvent]:
        return [event for event in self.events if event.event_type is event_type]

    def block_annotations(self) -> list[Mapping[str, str]]:
        return [
            {k: v for k, v in event.attributes.items() if k != "run_identity"}
            for event in self.of(AuditEventType.BLOCK_COMPLETED)
        ]


@asynccontextmanager
async def running(
    *providers: Any, log: EventLog | None = None, **options: Any
) -> AsyncIterator[Context]:
    observers = [] if log is None else [log]
    runtime = Runtime.development(providers=list(providers), observers=observers, **options)
    async with runtime.run("blocks-test") as ctx:
        yield ctx


@dataclass
class FakeCalls:
    """Verification calls that answer from fixed values and record what was asked."""

    invoked: Any = None
    looked_up: Any = None
    asked: list[tuple[str, str, str, Any]] = field(default_factory=list)

    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        self.asked.append(("invoke", resource, action, value))
        if isinstance(self.invoked, BaseException):
            raise self.invoked
        return self.invoked

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        self.asked.append(("lookup", resource, action, value))
        if isinstance(self.looked_up, BaseException):
            raise self.looked_up
        return self.looked_up


class NoCalls:
    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError("verifier must not call out")

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError("verifier must not call out")


async def verified(
    verifier: Any,
    subject: Any,
    evidence: Sequence[Any] = (),
    calls: Any = None,
) -> VerificationResult:
    result: VerificationResult = await verifier.verify(
        NoCalls() if calls is None else calls,
        snapshot_of(subject),
        tuple(snapshot_of(item) for item in evidence),
    )
    return result


def codes(result: VerificationResult) -> tuple[str, ...]:
    return tuple(diagnostic.code for diagnostic in result.diagnostics)
