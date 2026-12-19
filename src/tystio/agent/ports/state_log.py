from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any, Protocol

MODULE = "ports/state_log.py"


class StateLog(Protocol):
    """Optional: anchored = True when the records are anchored outside the process."""

    def records(self) -> Sequence[Mapping[str, Any]]: ...

    def append(self, record: Mapping[str, Any]) -> None: ...


class StatePurpose(StrEnum):
    POLICY = "policy"
    APPROVALS = "approvals"
    REPLAY = "replay"


class StateMode(StrEnum):
    BOOTSTRAP = "bootstrap"
    RESTORE = "restore"


__all__ = ["StateLog", "StateMode", "StatePurpose"]
