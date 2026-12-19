import asyncio
import concurrent.futures
import threading
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

from tystio.agent.sdk.errors import SdkError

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
        self._refuse_inside_a_loop(what, awaited)
        with self._lock:
            future = asyncio.run_coroutine_threadsafe(call(), self._started())
        try:
            return future.result()
        except concurrent.futures.CancelledError as cancelled:
            raise SdkError(
                f"{MODULE}: {self._owner}.{what}: its event loop closed before the call finished"
            ) from cancelled
        except BaseException:
            future.cancel()
            raise

    def require_own_loop(self, what: str) -> None:
        loop = self._loop
        if loop is not None and asyncio.get_running_loop() is not loop:
            raise SdkError(
                f"{MODULE}: {self._owner}.{what}: synchronous calls ran on its own event loop; "
                "close it with close()"
            )

    def close(self, closing: Callable[[], Coroutine[Any, Any, None]]) -> None:
        """Runs ``closing``, then stops the loop and its thread even when it failed."""
        # Why: calls still running on the loop are cancelled. After a failed close the owner may
        # call close again, which runs ``closing`` on a new loop.
        self._refuse_inside_a_loop("close", "await aclose()")
        try:
            self.run("close", "await aclose()", closing)
        finally:
            self._stop()

    def _stop(self) -> None:
        with self._lock:
            loop, thread = self._loop, self._thread
            self._loop = self._thread = None
        if loop is None or thread is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(_wind_down(), loop).result()
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join()
            loop.close()

    def _refuse_inside_a_loop(self, what: str, awaited: str) -> None:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        raise SdkError(
            f"{MODULE}: {self._owner}.{what}: an event loop is already running; use `{awaited}`"
        )

    def _started(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            loop = asyncio.new_event_loop()
            thread = threading.Thread(
                target=loop.run_forever, name=f"tystio-sync:{self._owner}", daemon=True
            )
            thread.start()
            self._loop, self._thread = loop, thread
        return self._loop


async def _wind_down() -> None:
    current = asyncio.current_task()
    running = [task for task in asyncio.all_tasks() if task is not current]
    for task in running:
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
    loop = asyncio.get_running_loop()
    await loop.shutdown_asyncgens()
    await loop.shutdown_default_executor()


__all__ = ["SyncLoop"]
