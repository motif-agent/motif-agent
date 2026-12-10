import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

MODULE = "core/policy/genesis.py"

GENESIS_RECORD = "genesis"
GENESIS_FORMAT = 1
LOG_ID_BYTES = 16
LOG_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
GENESIS_FIELDS = frozenset({"type", "format", "purpose", "log_id"})


class StatePurpose(StrEnum):
    POLICY = "policy"
    APPROVALS = "approvals"
    REPLAY = "replay"


class StateMode(StrEnum):
    BOOTSTRAP = "bootstrap"
    RESTORE = "restore"


class GenesisInvalid(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"{MODULE}: state: {reason}")
        self.reason = reason


class StateLog(Protocol):
    def records(self) -> Sequence[Mapping[str, Any]]: ...

    def append(self, record: Mapping[str, Any]) -> None: ...


@runtime_checkable
class AnchoredLog(Protocol):
    """A state log that says whether its records are anchored outside the process."""

    @property
    def anchored(self) -> bool: ...


def is_anchored(log: object) -> bool:
    """True only when the log declares ``anchored = True``."""
    return isinstance(log, AnchoredLog) and log.anchored is True


@dataclass(frozen=True)
class OpenedState:
    log_id: str
    records: tuple[Mapping[str, Any], ...]


def open_state_log(
    log: StateLog,
    purpose: StatePurpose,
    mode: StateMode,
    expected_log_id: str | None = None,
) -> OpenedState:
    if mode is StateMode.BOOTSTRAP:
        if expected_log_id is not None:
            raise GenesisInvalid("expected_log_id only applies when restoring")
        return _bootstrap(log, purpose)
    return _restore(log, purpose, expected_log_id)


def _bootstrap(log: StateLog, purpose: StatePurpose) -> OpenedState:
    if log.records():
        raise GenesisInvalid("bootstrap requires an empty log")
    log_id = secrets.token_hex(LOG_ID_BYTES)
    record = {
        "type": GENESIS_RECORD,
        "format": GENESIS_FORMAT,
        "purpose": purpose.value,
        "log_id": log_id,
    }
    try:
        log.append(record)
    except Exception as error:
        raise GenesisInvalid("genesis could not be written") from error
    return OpenedState(log_id, ())


def _restore(log: StateLog, purpose: StatePurpose, expected_log_id: str | None) -> OpenedState:
    records = tuple(log.records())
    if not records:
        raise GenesisInvalid("restore requires an existing log but the log is empty")
    first = records[0]
    if set(first) != GENESIS_FIELDS or first["type"] != GENESIS_RECORD:
        raise GenesisInvalid("restore requires a log that starts with a genesis record")
    format_version = first["format"]
    if type(format_version) is not int or format_version != GENESIS_FORMAT:
        raise GenesisInvalid("genesis format is not supported")
    if first["purpose"] != purpose.value:
        raise GenesisInvalid(f"log purpose does not match {purpose.value}")
    log_id = first["log_id"]
    if not isinstance(log_id, str) or LOG_ID_PATTERN.fullmatch(log_id) is None:
        raise GenesisInvalid("genesis log_id is malformed")
    if expected_log_id is not None and log_id != expected_log_id:
        raise GenesisInvalid("log_id does not match the expected log")
    return OpenedState(log_id, records[1:])


class StateLogFailed(Exception): ...


def check_state_arguments(
    source_file: str,
    state_log: object | None,
    state_mode: StateMode | None,
    expected_log_id: str | None,
) -> None:
    if state_mode is not None and state_log is None:
        raise ValueError(f"{source_file}: state_mode: requires a state_log")
    if state_log is not None and state_mode is None:
        raise ValueError(f"{source_file}: state_log: requires state_mode bootstrap or restore")
    if expected_log_id is not None and state_mode is not StateMode.RESTORE:
        raise ValueError(f"{source_file}: expected_log_id: requires state_mode=restore")


class DurableStateLog:
    def __init__(
        self,
        log: StateLog,
        purpose: StatePurpose,
        mode: StateMode,
        expected_log_id: str | None,
        *,
        invalid: Callable[[str], Exception],
        unavailable: Callable[[], Exception],
        failed_earlier_message: str,
    ) -> None:
        try:
            opened = open_state_log(log, purpose, mode, expected_log_id)
        except GenesisInvalid as error:
            raise invalid(error.reason) from error
        self._log = log
        self._failed = False
        self._failed_earlier_message = failed_earlier_message
        self.unavailable = unavailable
        self.mode = mode
        self.log_id = opened.log_id
        self.restored_records = opened.records

    @property
    def failed(self) -> bool:
        return self._failed

    @property
    def anchored(self) -> bool:
        return is_anchored(self._log)

    def append(self, record: Mapping[str, Any], *, refuse_when_failed: bool = True) -> None:
        if refuse_when_failed and self._failed:
            raise StateLogFailed from OSError(self._failed_earlier_message)
        try:
            self._log.append(record)
        except Exception as error:
            self._failed = True
            raise StateLogFailed from error
        except BaseException:
            self._failed = True
            raise


class DurableStateHolder:
    """The optional durable state log of a holder; a failed append raises its unavailable error."""

    _state: DurableStateLog | None = None

    @property
    def durable_state(self) -> bool:
        return self._state is not None

    @property
    def state_mode(self) -> StateMode | None:
        return None if self._state is None else self._state.mode

    @property
    def state_log_id(self) -> str | None:
        return None if self._state is None else self._state.log_id

    @property
    def state_anchored(self) -> bool:
        return self._state is not None and self._state.anchored

    def _append(self, record: Mapping[str, Any]) -> None:
        if self._state is None:
            return
        try:
            self._state.append(record)
        except StateLogFailed as error:
            raise self._state.unavailable() from error.__cause__


__all__ = [
    "AnchoredLog",
    "DurableStateHolder",
    "DurableStateLog",
    "GenesisInvalid",
    "StateLog",
    "StateLogFailed",
    "StateMode",
    "StatePurpose",
    "check_state_arguments",
    "is_anchored",
    "open_state_log",
]
