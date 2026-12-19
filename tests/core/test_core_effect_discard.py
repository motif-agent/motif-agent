import threading

from tystio.agent._internal.runtime.effects.access import discard_settled_calls_off_loop
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ports.journal import journal_traits


class Blocking:
    blocking = True
    durable = True

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.threads: list[threading.Thread] = []

    def discard_settled_calls(self, run_key: str) -> int:
        self.threads.append(threading.current_thread())
        if self.fail:
            raise OSError("database gone")
        return len(run_key)


class Keeping:
    durable = True


async def discard(journal: object) -> int:
    return await discard_settled_calls_off_loop(journal, journal_traits(journal), "run1")


async def test_a_blocking_journal_forgets_calls_on_its_serial_thread() -> None:
    journal = Blocking()
    assert await discard(journal) == 4
    assert journal.threads != [threading.current_thread()]


async def test_a_failed_cleanup_keeps_the_records_and_reports_none() -> None:
    journal = Blocking(fail=True)
    assert await discard(journal) == 0
    assert len(journal.threads) == 1


async def test_a_journal_that_does_not_block_is_cleaned_inline() -> None:
    assert await discard(InMemoryJournal()) == 0


async def test_a_journal_that_keeps_settled_calls_forgets_nothing() -> None:
    assert await discard(Keeping()) == 0
