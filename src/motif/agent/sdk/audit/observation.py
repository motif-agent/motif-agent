from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol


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


class ResultObserver(Protocol):
    def observe_result(self, observation: ResultObservation) -> None: ...


__all__ = [
    "ResultKind",
    "ResultObservation",
    "ResultObserver",
]
