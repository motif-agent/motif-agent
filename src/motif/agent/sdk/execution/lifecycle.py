import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from motif.agent.core.assurance.release import ReleaseResult
from motif.agent.core.runs.run_lifecycle import RunEvent, RunPhase, RunSnapshot, apply, initial
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.scopes import DEFAULT_MAX_RELEASE_RECORDS, ReleaseLedger

MODULE = "sdk/execution/lifecycle.py"


class RunNotActive(SdkError): ...


class RunLifecycle:
    def __init__(
        self, run_id: str, *, max_release_records: int = DEFAULT_MAX_RELEASE_RECORDS
    ) -> None:
        self.run_id = run_id
        self.snapshot: RunSnapshot = initial()
        self.holders: set[asyncio.Task[Any]] = set()
        self.last_release: ReleaseResult | None = None
        self.releases = ReleaseLedger(max_release_records)

    def _refuse(self) -> RunNotActive:
        return RunNotActive(f"{MODULE}: run: '{self.run_id}' is {self.snapshot.phase.value}")

    def _holds(self) -> bool:
        return asyncio.current_task() in self.holders

    def require_active(self) -> None:
        if self.snapshot.phase is not RunPhase.ACTIVE and not self._holds():
            raise self._refuse()

    @contextmanager
    def lease(self) -> Iterator[None]:
        if self._holds():
            yield
            return
        task = asyncio.current_task()
        if task is None:
            raise SdkError(f"{MODULE}: lease: '{self.run_id}' has no running task")
        granted = apply(self.snapshot, RunEvent.ACQUIRE)
        if granted == self.snapshot:
            raise self._refuse()
        self.snapshot = granted
        self.holders.add(task)
        try:
            yield
        finally:
            self.holders.discard(task)
            self.snapshot = apply(self.snapshot, RunEvent.RELEASE)

    def begin_closing(self) -> None:
        self.snapshot = apply(self.snapshot, RunEvent.CLOSE)

    def end(self, *, recorded: bool) -> None:
        event = RunEvent.END_RECORDED if recorded else RunEvent.END_NOT_RECORDED
        self.snapshot = apply(self.snapshot, event)

    @property
    def finished(self) -> bool:
        return self.snapshot.phase in {RunPhase.CLOSED, RunPhase.SUSPENDED}

    async def drain(self, seconds: float) -> None:
        others = {task for task in self.holders if task is not asyncio.current_task()}
        if not others:
            return
        try:
            _, pending = await asyncio.wait(others, timeout=seconds)
        except asyncio.CancelledError:
            for task in others:
                task.cancel()
            await asyncio.wait(others, timeout=seconds)
            raise
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.wait(pending, timeout=seconds)
        if self.snapshot.leases > 0:
            raise SdkError(
                f"{MODULE}: run: '{self.run_id}' still has {self.snapshot.leases} "
                "operations after they were cancelled"
            )


_CURRENT_RUN: ContextVar[RunLifecycle | None] = ContextVar("agent_current_run", default=None)


def current_run() -> RunLifecycle | None:
    lifecycle = _CURRENT_RUN.get()
    if lifecycle is None or lifecycle.finished:
        return None
    return lifecycle


def enter_run(lifecycle: RunLifecycle) -> RunLifecycle | None:
    previous = _CURRENT_RUN.get()
    _CURRENT_RUN.set(lifecycle)
    return previous


def leave_run(lifecycle: RunLifecycle, previous: RunLifecycle | None) -> None:
    if _CURRENT_RUN.get() is lifecycle:
        _CURRENT_RUN.set(previous)


__all__ = [
    "RunLifecycle",
    "RunNotActive",
    "current_run",
    "enter_run",
    "leave_run",
]
