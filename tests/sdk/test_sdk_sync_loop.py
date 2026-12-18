import asyncio
import threading

import pytest

from motif.agent.sdk import SdkError
from motif.agent.sdk.execution.sync_loop import SyncLoop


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
