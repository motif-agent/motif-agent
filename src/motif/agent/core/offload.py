import asyncio
import queue
import threading
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from motif.agent.core import forking

MODULE = "core/offload.py"
IDLE_SECONDS = 2.0
THREAD_NAME = "motif-journal-writer"


class WorkAbandoned(Exception): ...


@dataclass(eq=False)
class _Call:
    work: Callable[[], Any]
    loop: asyncio.AbstractEventLoop
    future: "asyncio.Future[Any]"


def _consume_outcome(future: "asyncio.Future[Any]") -> None:
    if not future.cancelled():
        future.exception()


def _resolve(call: _Call, result: Any, error: BaseException | None) -> None:
    if call.future.done():
        return
    if error is None:
        call.future.set_result(result)
    else:
        call.future.set_exception(error)


async def _settled(future: "asyncio.Future[Any]") -> None:
    while not future.done():
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError:
            continue
        except Exception:
            return


class SerialThread:
    def __init__(self, *, name: str = THREAD_NAME, idle_seconds: float = IDLE_SECONDS) -> None:
        if idle_seconds <= 0:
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
        call = _Call(work, loop, loop.create_future())
        call.future.add_done_callback(_consume_outcome)
        with self._lock:
            self._pending.add(call)
            self._queue.put(call)
            self._ensure_thread()
        try:
            result: R = await asyncio.shield(call.future)
        except asyncio.CancelledError:
            await _settled(call.future)
            raise
        return result

    def _ensure_thread(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                call = self._queue.get(timeout=self._idle_seconds)
            except queue.Empty:
                with self._lock:
                    if self._queue.empty():
                        self._thread = None
                        return
                continue
            with self._quiesce:
                self._perform(call)

    def _perform(self, call: _Call) -> None:
        result: Any = None
        error: BaseException | None = None
        try:
            result = call.work()
        except BaseException as failure:
            error = failure
        with self._lock:
            self._pending.discard(call)
        try:
            call.loop.call_soon_threadsafe(_resolve, call, result, error)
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
                _resolve(
                    call,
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
        return SerialThread()
    return existing
