import asyncio
import contextvars
import functools
import inspect
import threading
import weakref
from collections.abc import AsyncIterator, Callable, Coroutine, Sequence
from contextlib import asynccontextmanager
from typing import Any, cast

from motif.agent.sdk.errors import SdkError


def _validated(calls: Sequence[Any]) -> None:
    for index, call in enumerate(calls):
        if callable(call) or inspect.isawaitable(call):
            continue
        for held in calls:
            if inspect.iscoroutine(held):
                held.close()
        raise SdkError(
            f"sdk/execution/parallel.py: parallel: argument {index} must be a coroutine or a "
            "callable "
            f"returning one, not {type(call).__name__}"
        )


async def _result_of(call: Any) -> Any:
    produced = call() if callable(call) else call
    if not inspect.isawaitable(produced):
        raise SdkError(
            f"sdk/execution/parallel.py: parallel: {call!r} returned {type(produced).__name__}, "
            "not an awaitable"
        )
    return await produced


def _close_unstarted(calls: Sequence[Any]) -> None:
    for call in calls:
        if inspect.iscoroutine(call) and inspect.getcoroutinestate(call) == inspect.CORO_CREATED:
            call.close()


def _require_limit(calls: Sequence[Any], limit: int | None) -> None:
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
        _close_unstarted(calls)
        raise SdkError(
            "sdk/execution/parallel.py: parallel: limit must be a positive integer or None"
        )


async def run_parallel(calls: Sequence[Any], limit: int | None = None) -> list[Any]:
    _require_limit(calls, limit)
    _validated(calls)
    if limit is not None:
        try:
            return await run_bounded([functools.partial(_result_of, call) for call in calls], limit)
        finally:
            _close_unstarted(calls)
    results: list[Any] = [None] * len(calls)

    async def collect(index: int, call: Any) -> None:
        results[index] = await _result_of(call)

    failure: BaseException | None = None
    try:
        async with asyncio.TaskGroup() as group:
            for index, call in enumerate(calls):
                group.create_task(collect(index, call))
    except BaseExceptionGroup as grouped:
        first, *rest = grouped.exceptions
        for other in rest:
            first.add_note(
                f"sdk/execution/parallel.py: parallel: another call also failed: "
                f"{type(other).__name__}: {other}"
            )
        failure = first
    finally:
        _close_unstarted(calls)
    if failure is not None:
        raise failure
    return results


_eager_task = asyncio.create_eager_task_factory(asyncio.Task)


def _failed(task: "asyncio.Task[Any]") -> bool:
    return task.done() and not task.cancelled() and task.exception() is not None


async def run_bounded[T](
    calls: Sequence[Callable[[], Coroutine[Any, Any, T]]], limit: int
) -> list[T]:
    """Run calls with at most ``limit`` in flight, each starting eagerly.

    A call runs inline until it first waits, so calls that never wait (rule checks)
    finish in order without being scheduled, and only waiting calls overlap. The
    first failure cancels the rest and is raised as is.
    """
    loop = asyncio.get_running_loop()
    slots = asyncio.Semaphore(limit)

    async def bounded(call: Callable[[], Coroutine[Any, Any, T]]) -> T:
        async with slots:
            return await call()

    tasks: list[asyncio.Task[T]] = []
    try:
        for call in calls:
            tasks.append(_eager_task(loop, bounded(call)))
            if _failed(tasks[-1]):
                break
        pending = {task for task in tasks if not task.done()}
        while pending and not any(_failed(task) for task in tasks):
            _, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_EXCEPTION)
    finally:
        unfinished = [task for task in tasks if not task.done()]
        for task in unfinished:
            task.cancel()
        if unfinished:
            await asyncio.gather(*unfinished, return_exceptions=True)
    failures = [cast(BaseException, task.exception()) for task in tasks if _failed(task)]
    if failures:
        first, *rest = failures
        for other in rest:
            first.add_note(
                f"sdk/execution/parallel.py: run_bounded: another call also failed: "
                f"{type(other).__name__}: {other}"
            )
        raise first
    return [task.result() for task in tasks]


_HOLDING_SLOT: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "motif_holding_verification_slot", default=False
)


class SharedSlots:
    """A process-wide bound on work in flight, one FIFO semaphore per event loop.

    Work started while holding a slot (for example a nested run that a verifier's call
    leads to) does not wait for another one, so a full pool cannot deadlock itself.
    """

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.in_flight = 0
        self.peak = 0
        self._lock = threading.Lock()
        self._slots: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
            weakref.WeakKeyDictionary()
        )

    def _for(self, loop: asyncio.AbstractEventLoop) -> asyncio.Semaphore:
        with self._lock:
            slots = self._slots.get(loop)
            if slots is None:
                slots = asyncio.Semaphore(self.limit)
                self._slots[loop] = slots
            return slots

    @asynccontextmanager
    async def held(self) -> AsyncIterator[None]:
        if _HOLDING_SLOT.get():
            yield
            return
        async with self._for(asyncio.get_running_loop()):
            token = _HOLDING_SLOT.set(True)
            self._count(1)
            try:
                yield
            finally:
                self._count(-1)
                _HOLDING_SLOT.reset(token)

    def _count(self, change: int) -> None:
        with self._lock:
            self.in_flight += change
            self.peak = max(self.peak, self.in_flight)
