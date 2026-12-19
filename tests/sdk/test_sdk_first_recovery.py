import asyncio
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.sdk import Context
from tystio.agent.sdk.execution.recovery import FirstRecovery, JournalRecoveryFailed, RecoveryState
from tystio.agent.sdk.execution.runtime import services_of


def state_of(recovery: FirstRecovery) -> RecoveryState:
    return recovery.state


class Recoveries:
    def __init__(self, *, failures: int = 0, gate: threading.Event | None = None) -> None:
        self.calls = 0
        self.failures = failures
        self.gate = gate
        self.started = threading.Event()

    async def __call__(self) -> Mapping[str, EffectState]:
        self.calls += 1
        self.started.set()
        if self.gate is not None:
            await asyncio.to_thread(self.gate.wait, 5)
        if self.failures:
            self.failures -= 1
            raise OSError("journal unreadable")
        return {"effect-1": EffectState.UNKNOWN}


async def test_concurrent_first_runs_share_one_recovery_and_wait_for_it() -> None:
    gate = threading.Event()
    recoveries = Recoveries(gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    waiting = [asyncio.create_task(recovery.before_run()) for _ in range(5)]
    await asyncio.to_thread(recoveries.started.wait, 5)
    assert state_of(recovery) is RecoveryState.RECOVERING
    assert not any(task.done() for task in waiting)
    gate.set()
    await asyncio.gather(*waiting)
    assert recoveries.calls == 1
    assert state_of(recovery) is RecoveryState.READY


async def test_a_failed_recovery_reaches_every_waiter_and_refuses_later_runs() -> None:
    gate = threading.Event()
    recoveries = Recoveries(failures=1, gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    waiting = [asyncio.create_task(recovery.before_run()) for _ in range(3)]
    await asyncio.to_thread(recoveries.started.wait, 5)
    gate.set()
    outcomes = await asyncio.gather(*waiting, return_exceptions=True)
    assert all(
        isinstance(outcome, JournalRecoveryFailed) and isinstance(outcome.__cause__, OSError)
        for outcome in outcomes
    )
    with pytest.raises(JournalRecoveryFailed, match="failed, so no run starts") as later:
        await recovery.before_run()
    assert isinstance(later.value.__cause__, OSError)
    assert recoveries.calls == 1
    assert state_of(recovery) is RecoveryState.FAILED


async def test_an_explicit_retry_that_succeeds_lets_runs_start_again() -> None:
    recovery = FirstRecovery(Recoveries(failures=1), needed=True)
    with pytest.raises(JournalRecoveryFailed, match="no run starts"):
        await recovery.before_run()
    assert await recovery.retry() == {"effect-1": EffectState.UNKNOWN}
    assert state_of(recovery) is RecoveryState.READY
    await recovery.before_run()


async def test_a_retry_that_fails_after_the_first_recovery_keeps_runs_open() -> None:
    gate = threading.Event()
    recoveries = Recoveries(gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    gate.set()
    await recovery.before_run()
    gate.clear()
    recoveries.started.clear()
    recoveries.failures = 1
    retrying = asyncio.create_task(recovery.retry())
    await asyncio.to_thread(recoveries.started.wait, 5)
    joining = asyncio.create_task(recovery.retry())
    waiting = asyncio.create_task(recovery.before_run())
    await asyncio.sleep(0)
    gate.set()
    for caller in (retrying, joining):
        with pytest.raises(OSError, match="journal unreadable"):
            await caller
    await waiting
    assert state_of(recovery) is RecoveryState.READY
    assert recoveries.calls == 2


async def test_a_cancelled_waiter_leaves_the_recovery_running_for_the_others() -> None:
    gate = threading.Event()
    recoveries = Recoveries(gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    cancelled = asyncio.create_task(recovery.before_run())
    other = asyncio.create_task(recovery.before_run())
    await asyncio.to_thread(recoveries.started.wait, 5)
    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled
    assert state_of(recovery) is RecoveryState.RECOVERING
    gate.set()
    await other
    assert recoveries.calls == 1
    assert state_of(recovery) is RecoveryState.READY


async def test_a_cancelled_recovery_is_started_again_by_the_runs_waiting_for_it() -> None:
    started = asyncio.Event()
    calls: list[str] = []
    hanging: list[asyncio.Task[Any]] = []

    async def first_hangs() -> Mapping[str, EffectState]:
        calls.append("call")
        if len(calls) == 1:
            hanging.extend(filter(None, [asyncio.current_task()]))
            started.set()
            await asyncio.Event().wait()
        return {}

    recovery = FirstRecovery(first_hangs, needed=True)
    waiting = asyncio.create_task(recovery.before_run())
    await started.wait()
    hanging[0].cancel()
    await waiting
    assert calls == ["call", "call"]
    assert state_of(recovery) is RecoveryState.READY


async def test_a_retry_whose_recovery_is_cancelled_starts_another() -> None:
    started = asyncio.Event()
    calls: list[str] = []
    hanging: list[asyncio.Task[Any]] = []

    async def first_hangs() -> Mapping[str, EffectState]:
        calls.append("call")
        if len(calls) == 1:
            hanging.extend(filter(None, [asyncio.current_task()]))
            started.set()
            await asyncio.Event().wait()
        return {"effect-1": EffectState.UNKNOWN}

    recovery = FirstRecovery(first_hangs, needed=True)
    retrying = asyncio.create_task(recovery.retry())
    await started.wait()
    hanging[0].cancel()
    assert await retrying == {"effect-1": EffectState.UNKNOWN}
    assert calls == ["call", "call"]


async def test_a_cancelled_retry_caller_is_cancelled_without_stopping_the_recovery() -> None:
    gate = threading.Event()
    recoveries = Recoveries(gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    retrying = asyncio.create_task(recovery.retry())
    await asyncio.to_thread(recoveries.started.wait, 5)
    retrying.cancel()
    with pytest.raises(asyncio.CancelledError):
        await retrying
    gate.set()
    await recovery.settled()
    assert state_of(recovery) is RecoveryState.READY


async def test_a_journal_that_needs_no_first_recovery_never_blocks_a_run() -> None:
    recoveries = Recoveries(failures=1)
    recovery = FirstRecovery(recoveries, needed=False)
    await recovery.before_run()
    with pytest.raises(OSError, match="journal unreadable"):
        await recovery.retry()
    await recovery.before_run()
    assert state_of(recovery) is RecoveryState.READY
    assert recoveries.calls == 1


async def test_settled_waits_for_a_recovery_in_progress() -> None:
    gate = threading.Event()
    recoveries = Recoveries(gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    await recovery.settled()
    waiting = asyncio.create_task(recovery.before_run())
    await asyncio.to_thread(recoveries.started.wait, 5)
    settling = asyncio.create_task(recovery.settled())
    await asyncio.sleep(0)
    assert not settling.done()
    gate.set()
    await settling
    await waiting
    assert state_of(recovery) is RecoveryState.READY


def test_runs_on_different_event_loops_share_one_recovery() -> None:
    gate = threading.Event()
    recoveries = Recoveries(gate=gate)
    recovery = FirstRecovery(recoveries, needed=True)
    finished: list[str] = []

    def on_its_own_loop(name: str) -> None:
        asyncio.run(recovery.before_run())
        finished.append(name)

    threads = [threading.Thread(target=on_its_own_loop, args=(name,)) for name in "ab"]
    threads[0].start()
    assert recoveries.started.wait(5)
    threads[1].start()
    gate.set()
    for thread in threads:
        thread.join(5)
    assert sorted(finished) == ["a", "b"]
    assert recoveries.calls == 1


class UnreadableOnce(FileEffectJournal):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.reads = 0

    def unfinished(self) -> tuple[str, ...]:
        self.reads += 1
        if self.reads == 1:
            raise OSError("journal unreadable")
        return super().unfinished()


async def test_a_runtime_refuses_runs_until_its_failed_first_recovery_is_retried(
    tmp_path: Path,
) -> None:
    journal = UnreadableOnce(tmp_path / "effects.journal")
    app = App.development(audit=None, trace=None, banner=False, summary=False, journal=journal)

    @app.agent
    async def hello(ctx: Context) -> Any:
        return "hello"

    for _ in range(2):
        with pytest.raises(JournalRecoveryFailed):
            await app.arun(hello)
    assert state_of(services_of(app.runtime).recovery) is RecoveryState.FAILED
    assert await app.runtime.recover_effects() == {}
    assert await app.arun(hello) == "hello"
    await app.aclose()
