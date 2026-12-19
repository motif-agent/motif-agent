import asyncio
import concurrent.futures
import threading
from collections.abc import Callable, Coroutine, Mapping
from enum import Enum
from typing import Any

from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.sdk.errors import SdkError

MODULE = "sdk/execution/recovery.py"

Recovered = Mapping[str, EffectState]


class RecoveryState(Enum):
    PENDING = "pending"
    RECOVERING = "recovering"
    READY = "ready"
    FAILED = "failed"


class JournalRecoveryFailed(SdkError): ...


class FirstRecovery:
    """Recovers a journal once before the first run; every run waits for it, from any loop."""

    def __init__(
        self, recover: Callable[[], Coroutine[Any, Any, Recovered]], *, needed: bool
    ) -> None:
        self._recover = recover
        self._needed = needed
        self._lock = threading.Lock()
        self._state = RecoveryState.PENDING if needed else RecoveryState.READY
        self._attempt: concurrent.futures.Future[Recovered] = concurrent.futures.Future()
        self._attempt.set_result({})
        self._failure: BaseException | None = None
        self._settled_before = False

    @property
    def state(self) -> RecoveryState:
        return self._state

    async def before_run(self) -> None:
        while True:
            with self._lock:
                if self._state is RecoveryState.READY:
                    return
                if self._state is RecoveryState.FAILED:
                    raise self._refusal()
                attempt = self._attempt
                if self._state is RecoveryState.PENDING:
                    attempt = self._start()
            try:
                await asyncio.shield(asyncio.wrap_future(attempt))
            except asyncio.CancelledError:
                if attempt.cancelled():
                    continue
                raise
            except Exception:  # noqa: BLE001 -- the state now says whether runs may start
                continue
            return

    async def retry(self) -> Recovered:
        if not self._needed:
            return await self._recover()
        while True:
            with self._lock:
                attempt = self._attempt
                if self._state is not RecoveryState.RECOVERING:
                    attempt = self._start()
            try:
                return await asyncio.shield(asyncio.wrap_future(attempt))
            except asyncio.CancelledError:
                if attempt.cancelled():
                    continue
                raise

    async def settled(self) -> None:
        attempt = self._attempt
        if not attempt.done():
            await asyncio.wait((asyncio.wrap_future(attempt),))

    def _start(self) -> "concurrent.futures.Future[Recovered]":
        attempt: concurrent.futures.Future[Recovered] = concurrent.futures.Future()
        self._settled_before = self._state is RecoveryState.READY
        self._state, self._attempt = RecoveryState.RECOVERING, attempt
        task = asyncio.ensure_future(self._recover())
        task.add_done_callback(lambda finished: self._finished(attempt, finished))
        return attempt

    def _finished(
        self,
        attempt: "concurrent.futures.Future[Recovered]",
        task: "asyncio.Future[Recovered]",
    ) -> None:
        settled_before = self._settled_before
        with self._lock:
            if task.cancelled():
                self._state = RecoveryState.READY if settled_before else RecoveryState.PENDING
                attempt.cancel()
                return
            failure = task.exception()
            if failure is not None:
                if not settled_before:
                    self._state, self._failure = RecoveryState.FAILED, failure
                else:
                    self._state = RecoveryState.READY
                attempt.set_exception(failure)
                return
            self._state, self._failure = RecoveryState.READY, None
            attempt.set_result(task.result())

    def _refusal(self) -> JournalRecoveryFailed:
        error = JournalRecoveryFailed(
            f"{MODULE}: before_run: recovering the journal before the first run failed, "
            "so no run starts until runtime.recover_effects() succeeds"
        )
        error.__cause__ = self._failure
        return error


__all__ = ["FirstRecovery", "JournalRecoveryFailed", "RecoveryState"]
