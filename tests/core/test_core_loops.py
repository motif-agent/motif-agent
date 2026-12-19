import asyncio
import threading

import pytest

from tystio.agent.platform.loops import PerLoop, SharedSemaphore


def test_each_event_loop_gets_its_own_value() -> None:
    made: list[object] = []

    def make() -> object:
        made.append(object())
        return made[-1]

    per_loop = PerLoop(make)

    async def twice() -> tuple[object, object]:
        return per_loop.get(), per_loop.get()

    first = asyncio.run(twice())
    second = asyncio.run(twice())
    assert first[0] is first[1]
    assert second[0] is second[1]
    assert first[0] is not second[0]
    assert len(made) == 2


def test_a_value_needs_a_running_loop() -> None:
    with pytest.raises(RuntimeError, match="no running event loop"):
        PerLoop(object).get()


class Peak:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.now = 0
        self.peak = 0

    def change(self, by: int) -> None:
        with self.lock:
            self.now += by
            self.peak = max(self.peak, self.now)


def test_a_shared_semaphore_holds_one_limit_across_event_loops() -> None:
    semaphore = SharedSemaphore(2)
    peak = Peak()
    attempts = 12
    arrived = Peak()
    everyone_arrived = threading.Event()

    async def hold() -> None:
        arrived.change(1)
        if arrived.now == attempts:
            everyone_arrived.set()
        async with semaphore.held():
            peak.change(1)
            await asyncio.to_thread(everyone_arrived.wait, 5)
            peak.change(-1)

    def on_its_own_loop() -> None:
        async def many() -> None:
            await asyncio.gather(*(hold() for _ in range(attempts // 3)))

        asyncio.run(many())

    threads = [threading.Thread(target=on_its_own_loop) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert everyone_arrived.is_set()
    assert peak.peak == 2
    assert not semaphore.locked()


async def test_a_waiter_cancelled_before_its_turn_gives_nothing_away() -> None:
    semaphore = SharedSemaphore(1)
    await semaphore.acquire()
    waiting = asyncio.create_task(semaphore.acquire())
    await asyncio.sleep(0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    semaphore.release()
    assert not semaphore.locked()
    await asyncio.wait_for(semaphore.acquire(), 1)
    assert semaphore.locked()


async def test_a_waiter_cancelled_after_being_granted_passes_the_slot_on() -> None:
    semaphore = SharedSemaphore(1)
    await semaphore.acquire()
    granted = asyncio.create_task(semaphore.acquire())
    following = asyncio.create_task(semaphore.acquire())
    await asyncio.sleep(0)
    semaphore.release()
    await asyncio.sleep(0)
    granted.cancel()
    with pytest.raises(asyncio.CancelledError):
        await granted
    await asyncio.wait_for(following, 1)
    assert semaphore.locked()
    semaphore.release()
    assert not semaphore.locked()


async def test_a_waiter_cancelled_while_its_grant_is_on_the_way_passes_the_slot_on() -> None:
    semaphore = SharedSemaphore(1)
    await semaphore.acquire()
    granted = asyncio.create_task(semaphore.acquire())
    following = asyncio.create_task(semaphore.acquire())
    await asyncio.sleep(0)
    granted.cancel()
    semaphore.release()
    with pytest.raises(asyncio.CancelledError):
        await granted
    await asyncio.wait_for(following, 1)
    semaphore.release()
    assert not semaphore.locked()


async def test_a_grant_to_a_closed_loop_goes_to_the_next_waiter() -> None:
    semaphore = SharedSemaphore(1)
    await semaphore.acquire()
    abandoned = asyncio.new_event_loop()
    stranded: asyncio.Future[None] = abandoned.create_future()
    semaphore._waiters.append((abandoned, stranded))
    abandoned.close()
    following = asyncio.create_task(semaphore.acquire())
    await asyncio.sleep(0)
    semaphore.release()
    await asyncio.wait_for(following, 1)
    semaphore.release()
    assert not semaphore.locked()


def test_a_child_after_fork_starts_with_a_fresh_lock_and_no_waiters() -> None:
    semaphore = SharedSemaphore(1)
    loop = asyncio.new_event_loop()
    semaphore._waiters.append((loop, loop.create_future()))
    semaphore.renew_in_child()
    loop.close()
    assert not semaphore._waiters
    assert not semaphore.locked()
