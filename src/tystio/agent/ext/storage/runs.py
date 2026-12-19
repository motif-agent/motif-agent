"""A durable RunStore: one owner-only JSON file per run, replaced whole and synced on save."""

import hashlib
from pathlib import Path

from tystio.agent.ext.storage.records import JsonRecordStore, RecordCorrupt
from tystio.agent.sdk.execution._records import BackendError, RunRecord, RunState

MODULE = "ext/storage/runs.py"


def _record_key(run_id: str) -> str:
    return hashlib.sha256(run_id.encode("utf-8")).hexdigest()


class FileRunStore:
    def __init__(self, directory: Path | str) -> None:
        self._records = JsonRecordStore(directory)

    @property
    def directory(self) -> Path:
        return self._records.directory

    def save(self, record: RunRecord) -> None:
        self._records.put(_record_key(record.run_id), record.to_dict())

    def load(self, run_id: str) -> RunRecord | None:
        value = self._records.get(_record_key(run_id))
        if value is None:
            return None
        record = self._decoded(run_id, value)
        if record.run_id != run_id:
            raise RecordCorrupt(f"{MODULE}: {run_id}: the stored record is for another run")
        return record

    def running(self) -> tuple[str, ...]:
        found: list[str] = []
        corrupt: list[str] = []
        for key in self._records.keys():
            try:
                record = self._filed_under(key)
            except RecordCorrupt as error:
                corrupt.append(str(error))
                continue
            if record is not None and record.state is RunState.RUNNING:
                found.append(record.run_id)
        if corrupt:
            raise RecordCorrupt(
                f"{MODULE}: running: {len(corrupt)} stored record(s) cannot be trusted, so "
                "the runs to recover are unknown: " + "; ".join(sorted(corrupt))
            )
        return tuple(sorted(found))

    def _filed_under(self, key: str) -> RunRecord | None:
        value = self._records.get(key)
        if value is None:
            return None
        record = self._decoded(key, value)
        if _record_key(record.run_id) != key:
            raise RecordCorrupt(f"{MODULE}: {key}: the file name does not match its run")
        return record

    def _decoded(self, name: str, value: dict[str, object]) -> RunRecord:
        try:
            return RunRecord.from_dict(value)
        except (BackendError, KeyError, TypeError, ValueError, AttributeError) as error:
            raise RecordCorrupt(f"{MODULE}: {name}: not a run record: {error}") from error


__all__ = ["FileRunStore"]
