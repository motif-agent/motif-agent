from collections.abc import Mapping
from pathlib import Path
from typing import Any

from motif.agent.ext.storage.chainlog import CHAIN_FIELDS, ChainLog, ChainSpec, HeadAnchor
from motif.agent.ext.storage.entries import checked_entry_fields, decode_entry, encode_entry
from motif.agent.ext.storage.errors import PERSISTENCE_ERRORS, PERSISTENCE_POLICY

MODULE = "ext/storage/ledger.py"

LEDGER_SPEC = ChainSpec(
    module=MODULE,
    subject="ledger",
    body_fields=CHAIN_FIELDS | {"entry"},
    errors=PERSISTENCE_ERRORS,
    policy=PERSISTENCE_POLICY,
)


class FileRecordingLedger[E](ChainLog):
    def __init__(
        self,
        path: Path | str,
        entry_type: type[E],
        anchor: HeadAnchor | None = None,
        *,
        require_anchor: bool = False,
    ) -> None:
        self._entry_type = entry_type
        self._field_types = checked_entry_fields(entry_type)
        self._entries: list[E] = []
        super().__init__(
            path,
            LEDGER_SPEC,
            anchor=anchor,
            require_anchor=require_anchor,
        )

    def append(self, entry: E) -> None:
        with self._mutating_lock:
            self._require_open()
            self._commit_record({"entry": encode_entry(entry)})
            self._entries.append(entry)

    def entries(self) -> tuple[E, ...]:
        return tuple(self._entries)

    def _apply_replayed(self, body: Mapping[str, Any]) -> None:
        self._entries.append(decode_entry(self._entry_type, self._field_types, body["entry"]))


__all__ = ["LEDGER_SPEC", "FileRecordingLedger"]
