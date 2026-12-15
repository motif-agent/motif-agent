from collections.abc import Callable
from functools import partial

from motif.agent.core.effects.errors import IllegalTransition, JournalUnavailable
from motif.agent.core.effects.journal import (
    EffectJournal,
    JournalWrite,
    batch_writer,
    discard_settled_calls,
    is_blocking,
)
from motif.agent.core.runs.offload import SerialThread, WorkAbandoned, serial_thread_for

MODULE = "core/effects/access.py"


class JournalAccess:
    """Runs journal calls inline, or on the journal's serial thread when it blocks."""

    def __init__(self, journal: EffectJournal) -> None:
        self._journal = journal
        self._offload: SerialThread | None = (
            serial_thread_for(journal) if is_blocking(journal) else None
        )
        self._write_many, self._max_batch = batch_writer(journal)

    async def read[R](self, work: Callable[[], R]) -> R:
        if self._offload is None:
            return work()
        try:
            return await self._offload.call(work)
        except WorkAbandoned as error:
            raise JournalUnavailable(f"{MODULE}: journal: {error}") from error

    async def write(self, write: JournalWrite) -> None:
        if self._offload is None or self._write_many is None:
            await self.read(partial(self._write_one, write))
            return
        try:
            await self._offload.call_grouped(self._write_many, write, limit=self._max_batch)
        except WorkAbandoned as error:
            raise JournalUnavailable(f"{MODULE}: journal: {error}") from error

    async def record(self, write: JournalWrite) -> None:
        """Write, reporting any failure but an illegal transition as JournalUnavailable."""
        try:
            await self.write(write)
        except (IllegalTransition, JournalUnavailable):
            raise
        except Exception as error:
            raise JournalUnavailable(f"{MODULE}: journal: {error}") from error

    def _write_one(self, write: JournalWrite) -> None:
        if write.meta is not None:
            self._journal.begin(write.effect_id, write.meta)
        else:
            self._journal.append(write.effect_id, write.state)


async def discard_settled_calls_off_loop(journal: object, run_key: str) -> int:
    """discard_settled_calls on the journal's serial thread when it blocks; 0 if that fails."""
    if not is_blocking(journal):
        return discard_settled_calls(journal, run_key)
    try:
        return await serial_thread_for(journal).call(
            partial(discard_settled_calls, journal, run_key)
        )
    except Exception:  # noqa: BLE001 -- forgetting settled calls is housekeeping; keep the records
        return 0


__all__ = ["JournalAccess", "discard_settled_calls_off_loop"]
