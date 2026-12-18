from collections.abc import Callable
from functools import partial

from motif.agent._internal.runtime.runs.offload import (
    SerialThread,
    WorkAbandoned,
    serial_thread_for,
)
from motif.agent.kernel.effects.errors import IllegalTransition, JournalUnavailable
from motif.agent.ports.journal import EffectJournal, JournalTraits, JournalWrite

MODULE = "_internal/runtime/effects/access.py"


class JournalAccess:
    """Runs journal calls inline, or on the journal's serial thread when it blocks."""

    def __init__(self, journal: EffectJournal, traits: JournalTraits) -> None:
        self._journal = journal
        self._offload: SerialThread | None = serial_thread_for(journal) if traits.blocking else None
        self._write_many, self._max_batch = traits.write_many, traits.max_batch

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


async def discard_settled_calls_off_loop(
    journal: object, traits: JournalTraits, run_key: str
) -> int:
    """Forget the settled calls of ``run_key``, off the loop if the journal blocks; 0 on failure."""
    discard = traits.discard_settled_calls
    if discard is None:
        return 0
    if not traits.blocking:
        return discard(run_key)
    try:
        return await serial_thread_for(journal).call(partial(discard, run_key))
    except Exception:  # noqa: BLE001 -- forgetting settled calls is housekeeping; keep the records
        return 0


__all__ = ["JournalAccess", "discard_settled_calls_off_loop"]
