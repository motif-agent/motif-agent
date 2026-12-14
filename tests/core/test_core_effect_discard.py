import threading

import pytest

from motif.agent.core.effects.access import discard_settled_calls_off_loop
from motif.agent.core.effects.memory import InMemoryJournal


class Blocking:
    blocking = True

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.threads: list[threading.Thread] = []

    def discard_settled_calls(self, run_key: str) -> int:
        self.threads.append(threading.current_thread())
        if self.fail:
            raise OSError("database gone")
        return len(run_key)


async def test_a_blocking_journal_forgets_calls_on_its_serial_thread() -> None:
    journal = Blocking()
    assert await discard_settled_calls_off_loop(journal, "run1") == 4
    assert journal.threads != [threading.current_thread()]


async def test_a_failed_cleanup_keeps_the_records_and_reports_none() -> None:
    journal = Blocking(fail=True)
    assert await discard_settled_calls_off_loop(journal, "run1") == 0
    assert len(journal.threads) == 1


async def test_a_journal_that_does_not_block_is_cleaned_inline() -> None:
    assert await discard_settled_calls_off_loop(InMemoryJournal(), "run1") == 0
    assert await discard_settled_calls_off_loop(object(), "run1") == 0


@pytest.mark.parametrize("journal", [None])
async def test_no_journal_forgets_nothing(journal: object) -> None:
    assert await discard_settled_calls_off_loop(journal, "run1") == 0
