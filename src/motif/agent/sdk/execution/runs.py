import asyncio
import logging
import math
import os
import threading
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Any

from motif.agent._internal.runtime.runs.run_identity import (
    RUN_CAPACITY_EXCEEDED,
    RUN_ID_ACTIVE,
    RUN_ID_SUSPENDED,
    SUSPENDED_CAPACITY_EXCEEDED,
    ExternalRunId,
    OpenRuns,
    RunAdmissionRefused,
    RunIdentity,
    RunSequence,
)
from motif.agent.kernel.effects.errors import JournalUnavailable
from motif.agent.kernel.principal import PrincipalContext, PrincipalRef
from motif.agent.ports.journal import journal_traits
from motif.agent.sdk.errors import RunCapacityExceeded, RunIdActive, SdkError
from motif.agent.sdk.execution.limits import RuntimeLimits
from motif.agent.sdk.security.assembly import SecurityAssembly
from motif.agent.sdk.security.config import SecurityConfigurationError, SecurityPosture

MODULE = "sdk/execution/runs.py"

CANCELLED_RUN_GRACE_SECONDS = 5.0
DELEGATED_RUN_SEPARATOR = "~"
DEFAULT_PRINCIPAL = PrincipalContext(
    requester=PrincipalRef("user", "local-user"),
    actor=PrincipalRef("agent", "local-agent"),
    service=PrincipalRef("service", "local-service"),
    tenant_id="local-tenant",
)
_RUN_REFUSALS: Mapping[str, type[SdkError]] = MappingProxyType(
    {
        RUN_ID_ACTIVE: RunIdActive,
        RUN_ID_SUSPENDED: RunIdActive,
        RUN_CAPACITY_EXCEEDED: RunCapacityExceeded,
        SUSPENDED_CAPACITY_EXCEEDED: RunCapacityExceeded,
    }
)

RunCloser = Callable[[str], Awaitable[None]]


def current_task() -> "asyncio.Task[Any] | None":
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


def require_drain_seconds(seconds: float) -> None:
    number = not isinstance(seconds, bool) and isinstance(seconds, int | float)
    if not number or not math.isfinite(seconds) or seconds < 0:
        raise SdkError(
            f"{MODULE}: aclose: drain_seconds must be a finite number of seconds, zero or more"
        )


def require_principal(posture: SecurityPosture, principal: PrincipalContext) -> None:
    if posture is SecurityPosture.SECURE and principal == DEFAULT_PRINCIPAL:
        raise SecurityConfigurationError(
            f"{MODULE}: run: the SECURE posture needs the principal of the caller; "
            "the default principal would run every caller as one user and tenant. Pass "
            "principal=PrincipalContext(...) to app.arun, runtime.run, ExecutionRequest or "
            "OutputGate.check, or principal= to motif.agent.ext.integrations.fastapi.install"
        )


def require_journal_in_this_process(security: SecurityAssembly) -> None:
    if not security.journal_in_use:
        return
    journal = security.journal
    owner = journal_traits(journal).owner_pid
    if owner is not None and owner != os.getpid():
        raise JournalUnavailable(
            f"{MODULE}: run: the effect journal {type(journal).__name__} was opened "
            f"in process {owner} and this run is in forked process {os.getpid()}; it "
            "cannot see effects recorded by other processes. Build the runtime in each "
            "worker (for example in the FastAPI lifespan) or use PostgresEffectJournal"
        )


def require_own_run_id(external_id: str, *, delegated: bool) -> None:
    if not delegated and isinstance(external_id, str) and DELEGATED_RUN_SEPARATOR in external_id:
        raise SdkError(
            f"{MODULE}: run: run id {external_id!r} contains "
            f"'{DELEGATED_RUN_SEPARATOR}', which is reserved for delegated runs"
        )


class RunAdmission:
    """Admits runs, tracks the task of each and waits for them when the runtime drains."""

    _idle_waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None

    def __init__(
        self, open_runs: OpenRuns, limits: RuntimeLimits, *, sequence: RunSequence | None = None
    ) -> None:
        self.open_runs = open_runs
        self._sequence = sequence or RunSequence()
        self._max_open = limits.max_open_runs
        self._max_suspended = limits.max_suspended_runs
        self._tasks: dict[str, asyncio.Task[Any] | None] = {}
        self._tasks_lock = threading.RLock()
        self._closers: tuple[RunCloser, ...] = ()

    @property
    def count(self) -> int:
        return len(self._tasks)

    def allocate(self, started_at: datetime, external_id: str) -> RunIdentity:
        return self._sequence.allocate(ExternalRunId(started_at, external_id))

    def admit(
        self, external_id: str, *, started_at: datetime, resumes_suspended: bool
    ) -> RunIdentity:
        identity = self.allocate(started_at, external_id)
        try:
            self.open_runs.admit(
                identity,
                max_open=self._max_open,
                max_suspended=self._max_suspended,
                resumes_suspended=resumes_suspended,
            )
        except RunAdmissionRefused as refused:
            refusal = _RUN_REFUSALS.get(refused.reason, SdkError)
            raise refusal(f"{MODULE}: run: {refused.reason}: {refused.detail}") from refused
        with self._tasks_lock:
            self._tasks[identity.key] = current_task()
        return identity

    def release(self, identity: RunIdentity) -> None:
        """Drops the run's task; a run that never reached ``end`` retires, a suspended one stays."""
        with self._tasks_lock:
            if self._tasks.pop(identity.key, None) is not None or not self._tasks:
                self._run_ended()
        scope = self.open_runs.peek(identity.key)
        if scope is not None and not scope.suspended:
            self.open_runs.retire(identity.key)

    def end(self, key: str, *, recorded: bool) -> None:
        """A run whose end was recorded retires; an unrecorded end stays suspended for review."""
        if recorded:
            self.open_runs.retire(key)
        else:
            self.open_runs.suspend(key)

    def is_open(self, key: str) -> bool:
        return self.open_runs.is_open(key)

    def suspended_runs(self) -> tuple[str, ...]:
        return self.open_runs.suspended_external_ids()

    def abandon_suspended(self, external_id: str) -> bool:
        key = self.open_runs.suspended_key_of(external_id)
        if key is None:
            return False
        self.open_runs.retire(key)
        return True

    def add_closer(self, closer: RunCloser) -> None:
        self._closers = (*self._closers, closer)

    async def close_resources(self, external_id: str) -> None:
        for closer in self._closers:
            try:
                await closer(external_id)
            except Exception:
                logging.getLogger(__name__).warning(
                    f"{MODULE}: run: '{external_id}': a run closer failed",
                    exc_info=True,
                )

    async def drain(self, seconds: float, caller: "asyncio.Task[Any] | None") -> None:
        if await self._finished(seconds, caller):
            return
        for task in set(self.other_tasks(caller)):
            loop = task.get_loop()
            if loop is asyncio.get_running_loop():
                task.cancel()
            else:
                loop.call_soon_threadsafe(task.cancel)
        if not await self._finished(CANCELLED_RUN_GRACE_SECONDS, caller):
            logging.getLogger(__name__).warning(
                f"{MODULE}: aclose: %d runs did not end after they were cancelled; closing anyway",
                len(self.other_tasks(caller)),
            )

    def other_tasks(self, caller: "asyncio.Task[Any] | None") -> list["asyncio.Task[Any]"]:
        with self._tasks_lock:
            tasks = tuple(self._tasks.values())
        return [
            task for task in tasks if task is not None and task is not caller and not task.done()
        ]

    async def _finished(self, seconds: float, caller: "asyncio.Task[Any] | None") -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        while True:
            event = asyncio.Event()
            with self._tasks_lock:
                if not self.other_tasks(caller):
                    return True
                self._idle_waiter = (loop, event)
            try:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return False
                try:
                    await asyncio.wait_for(event.wait(), remaining)
                except TimeoutError:
                    return not self.other_tasks(caller)
            finally:
                with self._tasks_lock:
                    self._idle_waiter = None

    def _run_ended(self) -> None:
        with self._tasks_lock:
            waiter = self._idle_waiter
        if waiter is None:
            return
        loop, event = waiter
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            event.set()
        else:
            loop.call_soon_threadsafe(event.set)


__all__ = [
    "DEFAULT_PRINCIPAL",
    "DELEGATED_RUN_SEPARATOR",
    "RunAdmission",
]
