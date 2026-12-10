import asyncio
import math
import queue
import threading
import weakref
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.core.checks import require_count
from motif.agent.core.runs import forking

MODULE = "core/runs/offload.py"
IDLE_SECONDS = 2.0
THREAD_NAME = "motif-journal-writer"
DEFAULT_GROUP_LIMIT = 64

GroupWork = Callable[[Sequence[Any]], Sequence[Any]]


class WorkAbandoned(Exception): ...


def _is_positive_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 < value < math.inf


@dataclass(eq=False)
class _Call:
    work: Callable[[], Any] | None
    loop: asyncio.AbstractEventLoop
    future: "asyncio.Future[Any]"
    group: GroupWork | None = None
    item: Any = None
    limit: int = 1


def consume_outcome(future: "asyncio.Future[Any]") -> None:
    """Mark a future's exception as retrieved so the loop does not log it as unhandled."""
    if not future.cancelled():
        future.exception()


def settle(future: "asyncio.Future[Any]", result: Any, error: BaseException | None) -> None:
    """Set the result or the exception, unless the future is already done."""
    if future.done():
        return
    if error is None:
        future.set_result(result)
    else:
        future.set_exception(error)


async def _settled(future: "asyncio.Future[Any]") -> None:
    while not future.done():
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError:
            continue
        except Exception:  # noqa: BLE001 -- only waits for settlement; the caller gets the outcome
            return


class SerialThread:
    def __init__(self, *, name: str = THREAD_NAME, idle_seconds: float = IDLE_SECONDS) -> None:
        if not _is_positive_number(idle_seconds):
            raise ValueError(f"{MODULE}: idle_seconds: must be positive")
        self._name = name
        self._idle_seconds = idle_seconds
        self._lock = threading.Lock()
        self._queue: queue.SimpleQueue[_Call] = queue.SimpleQueue()
        self._pending: set[_Call] = set()
        self._thread: threading.Thread | None = None
        self._quiesce = forking.Quiesce()
        forking.track(self)

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._pending)

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None

    async def call[R](self, work: Callable[[], R]) -> R:
        loop = asyncio.get_running_loop()
        result: R = await self._submit(_Call(work, loop, loop.create_future()))
        return result

    async def call_grouped[T, R](
        self,
        group: Callable[[Sequence[T]], Sequence[R | BaseException]],
        item: T,
        *,
        limit: int = DEFAULT_GROUP_LIMIT,
    ) -> R:
        require_count(MODULE, "limit", limit, at_least=1)
        loop = asyncio.get_running_loop()
        result: R = await self._submit(
            _Call(None, loop, loop.create_future(), group=group, item=item, limit=limit)
        )
        return result

    async def _submit(self, call: _Call) -> Any:
        call.future.add_done_callback(consume_outcome)
        with self._lock:
            self._pending.add(call)
            self._queue.put(call)
            self._ensure_thread()
        try:
            return await asyncio.shield(call.future)
        except asyncio.CancelledError:
            await _settled(call.future)
            raise

    def _ensure_thread(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        held: _Call | None = None
        while True:
            if held is None:
                try:
                    call = self._queue.get(timeout=self._idle_seconds)
                except queue.Empty:
                    with self._lock:
                        if self._queue.empty():
                            self._thread = None
                            return
                    continue
            else:
                call, held = held, None
            if call.group is None:
                with self._quiesce:
                    self._perform(call)
                continue
            batch, held = self._gather(call)
            with self._quiesce:
                self._perform_group(batch)

    def _gather(self, first: _Call) -> tuple[list[_Call], _Call | None]:
        batch = [first]
        while len(batch) < first.limit:
            try:
                following = self._queue.get_nowait()
            except queue.Empty:
                break
            if following.group != first.group:
                return batch, following
            batch.append(following)
        return batch, None

    def _perform(self, call: _Call) -> None:
        result: Any = None
        error: BaseException | None = None
        try:
            if call.work is None:
                raise RuntimeError(f"{MODULE}: call: no work was given")
            result = call.work()
        except BaseException as failure:  # noqa: BLE001 -- the worker passes any failure to the caller's future
            error = failure
        self._finish(call, result, error)

    def _perform_group(self, batch: list[_Call]) -> None:
        group = batch[0].group
        outcomes: Sequence[Any] = ()
        error: BaseException | None = None
        try:
            if group is None:
                raise RuntimeError(f"{MODULE}: call_grouped: no group work was given")
            outcomes = group(tuple(call.item for call in batch))
            if len(outcomes) != len(batch):
                raise RuntimeError(
                    f"{MODULE}: call_grouped: {len(outcomes)} outcomes returned for "
                    f"{len(batch)} items"
                )
        except BaseException as failure:  # noqa: BLE001 -- the worker passes any failure to the callers' futures
            error = failure
        for position, call in enumerate(batch):
            if error is not None:
                self._finish(call, None, error)
            elif isinstance(outcomes[position], BaseException):
                self._finish(call, None, outcomes[position])
            else:
                self._finish(call, outcomes[position], None)

    def _finish(self, call: _Call, result: Any, error: BaseException | None) -> None:
        with self._lock:
            self._pending.discard(call)
        try:
            call.loop.call_soon_threadsafe(settle, call.future, result, error)
        except RuntimeError:
            return

    def before_fork(self) -> None:
        self._quiesce.hold_for_fork()

    def after_fork_in_parent(self) -> None:
        self._quiesce.release_in_parent()

    def after_fork_in_child(self) -> None:
        orphaned = tuple(self._pending)
        self._quiesce.renew_in_child()
        self._lock = threading.Lock()
        self._queue = queue.SimpleQueue()
        self._pending = set()
        self._thread = None
        for call in orphaned:
            try:
                settle(
                    call.future,
                    None,
                    WorkAbandoned(
                        f"{MODULE}: call: queued before a fork and not run in the child process"
                    ),
                )
            except RuntimeError:
                continue


_THREADS: "weakref.WeakKeyDictionary[Any, SerialThread]" = weakref.WeakKeyDictionary()


def serial_thread_for(owner: Any) -> SerialThread:
    try:
        existing = _THREADS.get(owner)
        if existing is None:
            existing = _THREADS.setdefault(owner, SerialThread())
    except TypeError:
        raise TypeError(
            f"{MODULE}: serial_thread_for: owner must support weak references"
        ) from None
    return existing


__all__ = ["SerialThread", "WorkAbandoned", "consume_outcome", "serial_thread_for", "settle"]
