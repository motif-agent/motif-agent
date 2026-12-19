from collections.abc import Iterator
from pathlib import Path

import pytest

from journal_contract import JournalContract, JournalHarness
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.ports.journal import EffectJournal


def _no_leases() -> None:
    return None


class TestInMemoryJournalContract(JournalContract):
    @pytest.fixture
    def harness(self) -> JournalHarness:
        return JournalHarness(InMemoryJournal(), expire=_no_leases)


class TestFileEffectJournalContract(JournalContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> Iterator[JournalHarness]:
        path = tmp_path / "effects.log"

        def reopen(journal: EffectJournal) -> EffectJournal:
            assert isinstance(journal, FileEffectJournal)
            journal.close()
            return FileEffectJournal(path)

        harness = JournalHarness(FileEffectJournal(path), expire=_no_leases, reopen=reopen)
        yield harness
        assert isinstance(harness.journal, FileEffectJournal)
        harness.journal.close()


async def test_a_reopened_file_journal_replays_the_histories_recovery_wrote(tmp_path: Path) -> None:
    from journal_contract import META, S, recorded, rig

    path = tmp_path / "effects.log"
    journal = FileEffectJournal(path)
    recorded(journal, "retry", S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN, S.AUTHORIZED)
    recorded(journal, "failed", S.AUTHORIZED, S.DISPATCHED, S.FAILED, S.AUTHORIZED)
    assert await rig(journal).effects.arecover() == {"retry": S.UNKNOWN, "failed": S.FAILED}
    journal.close()
    reopened = FileEffectJournal(path)
    try:
        assert reopened.history("retry")[-3:] == (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN)
        assert reopened.history("failed")[-3:] == (S.AUTHORIZED, S.DISPATCHED, S.FAILED)
        assert reopened.meta_of("retry") == META
        assert reopened.unfinished() == ()
    finally:
        reopened.close()
