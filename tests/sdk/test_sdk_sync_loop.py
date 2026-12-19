import asyncio
import threading

import pytest

from tystio.agent.sdk import SdkError
from tystio.agent.sdk.execution.sync_loop import SyncLoop


async def current_loop() -> asyncio.AbstractEventLoop:
    return asyncio.get_running_loop()


def test_every_synchronous_call_runs_on_one_loop_until_close() -> None:
    sync = SyncLoop("Owner")
    first = sync.run("run", "await arun()", current_loop)
    assert sync.run("run", "await arun()", current_loop) is first
    seen: list[asyncio.AbstractEventLoop] = []
    threads = [
        threading.Thread(target=lambda: seen.append(sync.run("run", "x", current_loop)))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert seen == [first] * 4
    closed: list[asyncio.AbstractEventLoop] = []

    async def closing() -> None:
        closed.append(asyncio.get_running_loop())

    sync.close(closing)
    assert closed == [first]
    assert first.is_closed()


def test_a_synchronous_call_inside_a_running_loop_is_refused() -> None:
    sync = SyncLoop("Owner")

    async def main() -> None:
        with pytest.raises(
            SdkError,
            match=r"sync_loop.py: Owner.run: an event loop is already running; use `await arun",
        ):
            sync.run("run", "await arun()", current_loop)

    asyncio.run(main())


def test_aclose_from_another_loop_is_refused_once_synchronous_calls_ran() -> None:
    sync = SyncLoop("Owner")

    async def check() -> None:
        sync.require_own_loop("aclose")

    asyncio.run(check())
    sync.run("run", "x", current_loop)
    with pytest.raises(SdkError, match="sync_loop.py: Owner.aclose: synchronous calls ran"):
        asyncio.run(check())
    sync.run("run", "x", check)

    async def nothing() -> None:
        return None

    sync.close(nothing)


def test_an_error_in_the_call_reaches_the_caller_and_the_loop_stays_usable() -> None:
    sync = SyncLoop("Owner")

    async def failing() -> None:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        sync.run("run", "x", failing)
    assert sync.run("run", "x", current_loop) is not None

    async def nothing() -> None:
        return None

    sync.close(nothing)


def test_a_failed_close_still_stops_the_thread_and_closes_the_loop() -> None:
    sync = SyncLoop("Owner")
    first = sync.run("run", "x", current_loop)

    async def failing() -> None:
        raise OSError("provider would not close")

    with pytest.raises(OSError, match="provider would not close"):
        sync.close(failing)
    assert first.is_closed()
    assert not any(thread.name == "tystio-sync:Owner" for thread in threading.enumerate())


def test_a_close_after_a_failed_one_runs_again_on_a_new_loop() -> None:
    sync = SyncLoop("Owner")
    attempts: list[asyncio.AbstractEventLoop] = []

    async def failing_once() -> None:
        attempts.append(asyncio.get_running_loop())
        if len(attempts) == 1:
            raise OSError("journal would not close")

    with pytest.raises(OSError, match="journal would not close"):
        sync.close(failing_once)
    sync.close(failing_once)
    assert len(attempts) == 2
    assert attempts[0] is not attempts[1]
    assert all(loop.is_closed() for loop in attempts)


def test_close_cancels_a_call_still_running_on_the_loop() -> None:
    sync = SyncLoop("Owner")
    entered = threading.Event()
    outcome: list[BaseException] = []

    async def forever() -> None:
        entered.set()
        await asyncio.Event().wait()

    def caller() -> None:
        try:
            sync.run("run", "await arun()", forever)
        except SdkError as error:
            outcome.append(error)

    thread = threading.Thread(target=caller)
    thread.start()
    assert entered.wait(5)

    async def nothing() -> None:
        return None

    sync.close(nothing)
    thread.join(5)
    assert not thread.is_alive()
    assert len(outcome) == 1
    assert "its event loop closed before the call finished" in str(outcome[0])


def test_concurrent_and_repeated_closes_each_finish() -> None:
    sync = SyncLoop("Owner")
    first = sync.run("run", "x", current_loop)
    closes: list[int] = []

    async def closing() -> None:
        closes.append(1)

    threads = [threading.Thread(target=sync.close, args=(closing,)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    sync.close(closing)
    assert first.is_closed()
    assert len(closes) == 3
    assert sync.run("run", "x", current_loop) is not first
    sync.close(closing)


def test_close_shuts_the_default_executor_down() -> None:
    sync = SyncLoop("Owner")
    ran: list[str] = []

    async def uses_the_executor() -> None:
        await asyncio.to_thread(ran.append, "work")

    sync.run("run", "x", uses_the_executor)

    async def nothing() -> None:
        return None

    sync.close(nothing)
    assert ran == ["work"]
    assert not any(
        thread.name.startswith("asyncio_") and thread.is_alive() for thread in threading.enumerate()
    )


def test_close_inside_a_running_loop_is_refused_and_keeps_the_loop() -> None:
    sync = SyncLoop("Owner")
    first = sync.run("run", "x", current_loop)

    async def nothing() -> None:
        return None

    async def main() -> None:
        with pytest.raises(SdkError, match="Owner.close: an event loop is already running"):
            sync.close(nothing)

    asyncio.run(main())
    assert not first.is_closed()
    sync.close(nothing)


def test_stopping_a_loop_another_close_already_took_does_nothing() -> None:
    sync = SyncLoop("Owner")
    sync._stop()
    assert sync.run("run", "x", current_loop) is not None

    async def nothing() -> None:
        return None

    sync.close(nothing)
