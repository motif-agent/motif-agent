from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from tystio.agent.kernel.checks import require_nonempty_text

MODULE = "sdk/audit/observation.py"


class ResultKind(StrEnum):
    BLOCK = "block"
    RELEASE = "release"


@dataclass(frozen=True)
class ResultObservation:
    kind: ResultKind
    run_id: str
    value: Any
    agent_id: str | None = None
    node_id: str | None = None
    operation_id: str | None = None
    parent_operation_id: str | None = None
    decision: str | None = None
    reason_code: str | None = None
    diagnostic_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "run_id", self.run_id)


class ResultObserver(Protocol):
    def observe_result(self, observation: ResultObservation) -> None: ...


__all__ = [
    "ResultKind",
    "ResultObservation",
    "ResultObserver",
]
