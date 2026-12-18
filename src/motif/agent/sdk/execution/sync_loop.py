import asyncio
import threading
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

from motif.agent.sdk.errors import SdkError

MODULE = "sdk/execution/sync_loop.py"

Result = TypeVar("Result")


class SyncLoop:
    """One event loop, on its own thread, that every synchronous call of its owner runs on."""

    def __init__(self, owner: str) -> None:
        self._owner = owner
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    def run(
        self, what: str, awaited: str, call: Callable[[], Coroutine[Any, Any, Result]]
    ) -> Result:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            future = asyncio.run_coroutine_threadsafe(call(), self._started())
            try:
                return future.result()
            except BaseException:
                future.cancel()
                raise
        raise SdkError(
            f"{MODULE}: {self._owner}.{what}: an event loop is already running; use `{awaited}`"
        )

    def require_own_loop(self, what: str) -> None:
        loop = self._loop
        if loop is not None and asyncio.get_running_loop() is not loop:
            raise SdkError(
                f"{MODULE}: {self._owner}.{what}: synchronous calls ran on its own event loop; "
                "close it with close()"
            )

    def close(self, closing: Callable[[], Coroutine[Any, Any, None]]) -> None:
        self.run("close", "await aclose()", closing)
        with self._lock:
            loop, thread = self._loop, self._thread
            self._loop = self._thread = None
        if loop is None or thread is None:
            return
        asyncio.run_coroutine_threadsafe(loop.shutdown_asyncgens(), loop).result()
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
        loop.close()

    def _started(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                thread = threading.Thread(
                    target=loop.run_forever, name=f"motif-sync:{self._owner}", daemon=True
                )
                thread.start()
                self._loop, self._thread = loop, thread
            return self._loop


__all__ = ["SyncLoop"]
