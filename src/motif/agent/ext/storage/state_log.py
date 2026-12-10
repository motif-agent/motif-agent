from collections.abc import Mapping
from pathlib import Path
from typing import Any

from motif.agent.ext.storage.chainlog import (
    CHAIN_FIELDS,
    AnchorFault,
    ChainErrors,
    ChainLog,
    ChainPolicy,
    HeadAnchor,
)

MODULE = "ext/storage/state_log.py"


class StateLogError(Exception): ...


class StateLogCorrupt(StateLogError): ...


class StateLogLocked(StateLogError): ...


class StateLogClosed(StateLogError): ...


class StateLogFailed(StateLogError): ...


def state_log_anchor_fault(fault: AnchorFault, message: str) -> Exception:
    return StateLogCorrupt(f"{message}: log does not match its anchor")


STATE_LOG_POLICY = ChainPolicy(
    module=MODULE,
    subject="log",
    body_fields=CHAIN_FIELDS | {"record"},
    errors=ChainErrors(
        corrupt=StateLogCorrupt,
        locked=StateLogLocked,
        closed=StateLogClosed,
        anchor_fault=state_log_anchor_fault,
    ),
    max_records_ahead_of_anchor=1,
    adopt_unanchored_records=False,
    catch_up_anchor_on_open=True,
)


class FileStateLog(ChainLog):
    def __init__(self, path: str | Path, *, anchor: HeadAnchor | None = None) -> None:
        self._records: list[Mapping[str, Any]] = []
        self._failed = False
        super().__init__(path, STATE_LOG_POLICY, anchor=anchor, require_anchor=False)

    @property
    def anchored(self) -> bool:
        return self._authenticator is not None

    def records(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self._records)

    def append(self, record: Mapping[str, Any]) -> None:
        with self._mutating:
            self._append(record)

    def _append(self, record: Mapping[str, Any]) -> None:
        self._require_open()
        if self._failed:
            raise StateLogFailed(self._message("an earlier write failed"))
        try:
            sealed = self._seal({"record": dict(record)})
        except (TypeError, ValueError) as error:
            raise StateLogError(self._message("record is not encodable")) from error
        try:
            self._commit_sealed(sealed)
            self._records.append(dict(record))
            self._advance_anchor()
        except BaseException as error:
            self._failed = True
            if isinstance(error, Exception):
                raise StateLogFailed(self._message("write failed")) from error
            raise

    def _on_anchor_write_failed(self) -> None:
        return None

    def _apply_replayed(self, body: Mapping[str, Any]) -> None:
        record = body["record"]
        if not isinstance(record, dict):
            raise ValueError(f"{MODULE}: apply_replayed: record is not an object")
        self._records.append(record)


__all__ = [
    "FileStateLog",
    "StateLogClosed",
    "StateLogCorrupt",
    "StateLogError",
    "StateLogFailed",
    "StateLogLocked",
    "state_log_anchor_fault",
]
