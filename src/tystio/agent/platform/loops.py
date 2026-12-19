import asyncio
import threading
import weakref
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager


class PerLoop[T]:
    """One value for each running event loop, made on first use and dropped with its loop."""

    def __init__(self, make: Callable[[], T]) -> None:
        self._make = make
        self._lock = threading.Lock()
        self._values: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, T] = (
            weakref.WeakKeyDictionary()
        )

    def get(self) -> T:
        loop = asyncio.get_running_loop()
        with self._lock:
            value = self._values.get(loop)
            if value is None:
                value = self._values[loop] = self._make()
            return value


class SharedSemaphore:
    """One limit for every event loop and thread that acquires it, unlike asyncio.Semaphore."""

    def __init__(self, limit: int) -> None:
        self._lock = threading.Lock()
        self._free = limit
        self._waiters: deque[tuple[asyncio.AbstractEventLoop, asyncio.Future[None]]] = deque()

    def locked(self) -> bool:
        with self._lock:
            return self._free == 0

    def renew_in_child(self) -> None:
        self._lock = threading.Lock()
        self._waiters.clear()

    @asynccontextmanager
    async def held(self) -> AsyncIterator[None]:
        await self.acquire()
        try:
            yield
        finally:
            self.release()

    async def acquire(self) -> None:
        loop = asyncio.get_running_loop()
        with self._lock:
            if self._free > 0 and not self._waiters:
                self._free -= 1
                return
            granted: asyncio.Future[None] = loop.create_future()
            waiter = (loop, granted)
            self._waiters.append(waiter)
        try:
            await granted
        except asyncio.CancelledError:
            with self._lock:
                if waiter in self._waiters:
                    self._waiters.remove(waiter)
                    raise
            if not granted.cancelled():
                self.release()
            raise

    def release(self) -> None:
        with self._lock:
            while self._waiters:
                loop, granted = self._waiters.popleft()
                try:
                    loop.call_soon_threadsafe(self._grant, granted)
                except RuntimeError:
                    continue
                return
            self._free += 1

    def _grant(self, granted: "asyncio.Future[None]") -> None:
        if granted.done():
            self.release()
        else:
            granted.set_result(None)


__all__ = ["PerLoop", "SharedSemaphore"]
