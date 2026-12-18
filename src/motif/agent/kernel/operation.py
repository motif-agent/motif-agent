from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum

from motif.agent.kernel.checks import require_nonempty_text
from motif.agent.kernel.principal import PrincipalContext

MODULE = "kernel/operation.py"


DEFAULT_ADAPTER_ID = "adapter"


DEFAULT_POLICY_VERSION = "policy-1"


MODEL_ACTION = "complete"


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


def discard_pending(pending: object) -> None:
    close = getattr(pending, "close", None)
    if callable(close):
        close()


__all__ = [
    "Adapter",
    "AsyncExecutionGuard",
    "DeniedBeforeDispatch",
    "ExecutionGuard",
    "ExecutionMode",
    "MODEL_ACTION",
    "MediationDenied",
    "Operation",
    "OperationKind",
    "PayloadGuard",
    "Route",
    "Rule",
    "discard_pending",
]
