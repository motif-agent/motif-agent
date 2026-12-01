import asyncio
import inspect
import itertools
import logging
import os
import secrets
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
from typing import Any, Protocol

from motif.agent.core.digest import Snapshot
from motif.agent.core.mediation.kernel import (
    DeniedBeforeDispatch,
    Kernel,
    MediationDenied,
    Operation,
    OperationKind,
    Route,
)
from motif.agent.core.runs.offload import SerialThread, WorkAbandoned, serial_thread_for


class EffectState(StrEnum):
    INTENT_RECORDED = "intent_recorded"
    AUTHORIZED = "authorized"
    DISPATCHED = "dispatched"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    UNKNOWN = "unknown"
    HUMAN_REVIEW = "human_review"
    ABANDONED = "abandoned"


LEGAL_TRANSITIONS: Mapping[EffectState, frozenset[EffectState]] = {
    EffectState.INTENT_RECORDED: frozenset({EffectState.AUTHORIZED, EffectState.ABANDONED}),
    EffectState.AUTHORIZED: frozenset({EffectState.DISPATCHED, EffectState.ABANDONED}),
    EffectState.DISPATCHED: frozenset(
        {EffectState.CONFIRMED, EffectState.FAILED, EffectState.UNKNOWN}
    ),
    EffectState.UNKNOWN: frozenset(
        {
            EffectState.CONFIRMED,
            EffectState.FAILED,
            EffectState.HUMAN_REVIEW,
            EffectState.AUTHORIZED,
        }
    ),
    EffectState.FAILED: frozenset({EffectState.AUTHORIZED}),
    EffectState.CONFIRMED: frozenset(),
    EffectState.HUMAN_REVIEW: frozenset(),
    EffectState.ABANDONED: frozenset(),
}


class RecoveryMode(StrEnum):
    IDEMPOTENT_KEY = "idempotent_key"
    STATUS_LOOKUP = "status_lookup"
    NONE = "none"


class LookupResult(StrEnum):
    APPLIED = "applied"
    NOT_APPLIED = "not_applied"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class EffectMeta:
    route: Route
    payload_digest: str
    recovery: RecoveryMode


class IllegalTransition(Exception): ...


class AsyncHookRefused(Exception): ...


class JournalUnavailable(Exception): ...


class RetryNotSafe(Exception): ...


class DefinitelyNotExecuted(Exception): ...


class EffectJournal(Protocol):
    def begin(self, effect_id: str, meta: EffectMeta) -> None: ...

    def append(self, effect_id: str, state: EffectState) -> None: ...

    def state_of(self, effect_id: str) -> EffectState | None: ...

    def meta_of(self, effect_id: str) -> EffectMeta: ...

    def history(self, effect_id: str) -> tuple[EffectState, ...]: ...

    def unfinished(self) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class JournalWrite:
    effect_id: str
    state: EffectState
    meta: EffectMeta | None = None

    @property
    def begins(self) -> bool:
        return self.meta is not None


JournalWriteMany = Callable[[Sequence[JournalWrite]], Sequence[Exception | None]]


class BatchEffectJournal(EffectJournal, Protocol):
    @property
    def max_batch(self) -> int: ...

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]: ...


UNFINISHED_STATES = frozenset(
    {EffectState.INTENT_RECORDED, EffectState.AUTHORIZED, EffectState.DISPATCHED}
)


GLOBAL_EFFECT_PREFIX = "g:"
RUN_EFFECT_PREFIX = "r:"
CALL_EFFECT_PREFIX = "c:"
RESERVED_EFFECT_PREFIXES = (GLOBAL_EFFECT_PREFIX, RUN_EFFECT_PREFIX, CALL_EFFECT_PREFIX)
STABLE_RUN_MARK = "="
SETTLED_STATES = frozenset({EffectState.CONFIRMED, EffectState.FAILED, EffectState.ABANDONED})
DISCARDABLE_CALL_STATES = SETTLED_STATES


class GeneratedEffectId(str):
    __slots__ = ()


def effect_id_part(text: str) -> str:
    return text.replace("%", "%25").replace(":", "%3A")


def call_effect_prefix(run_key: str) -> str:
    if not run_key or ":" in run_key:
        raise ValueError("core/effects.py: effect_ids: run key must be non-empty without ':'")
    return f"{CALL_EFFECT_PREFIX}{run_key}:"


def _call_run_key(effect_id: str) -> str | None:
    if not effect_id.startswith(CALL_EFFECT_PREFIX):
        return None
    return effect_id[len(CALL_EFFECT_PREFIX) :].split(":", 1)[0]


class InMemoryJournal:
    def __init__(self, max_settled: int | None = None) -> None:
        if max_settled is not None and (isinstance(max_settled, bool) or max_settled < 1):
            raise ValueError("core/effects.py: InMemoryJournal: max_settled must be at least 1")
        self._max_settled = max_settled
        self._settled: OrderedDict[str, None] = OrderedDict()
        self._histories: dict[str, list[EffectState]] = {}
        self._meta: dict[str, EffectMeta] = {}
        self._call_ids: dict[str, set[str]] = {}
        self._owner_pid = os.getpid()

    @property
    def owner_pid(self) -> int:
        return self._owner_pid

    def _require_owner_process(self) -> None:
        if os.getpid() != self._owner_pid:
            raise JournalUnavailable(
                "core/effects.py: InMemoryJournal: created in process "
                f"{self._owner_pid} but used in process {os.getpid()}; a forked copy cannot "
                "see effects recorded by other processes, so duplicates would not be "
                "detected; build the runtime after the fork or configure a shared durable "
                "journal"
            )

    def check_begin(self, effect_id: str) -> None:
        self._require_owner_process()
        if effect_id in self._histories:
            raise IllegalTransition(f"core/effects.py: effect: '{effect_id}' already has a record")

    def check_append(self, effect_id: str, state: EffectState) -> None:
        current = self._histories[effect_id][-1]
        if state not in LEGAL_TRANSITIONS[current]:
            raise IllegalTransition(
                f"core/effects.py: effect: '{effect_id}' cannot go from {current} to {state}"
            )

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        self.check_begin(effect_id)
        self._histories[effect_id] = [EffectState.INTENT_RECORDED]
        self._meta[effect_id] = meta
        run_key = _call_run_key(effect_id)
        if run_key is not None:
            self._call_ids.setdefault(run_key, set()).add(effect_id)

    def discard_settled_calls(self, run_key: str) -> int:
        effect_ids = self._call_ids.pop(run_key, None)
        if not effect_ids:
            return 0
        kept: set[str] = set()
        for effect_id in effect_ids:
            history = self._histories.get(effect_id)
            if history is None:
                continue
            if history[-1] in DISCARDABLE_CALL_STATES:
                self._forget(effect_id)
            else:
                kept.add(effect_id)
        if kept:
            self._call_ids.setdefault(run_key, set()).update(kept)
        return len(effect_ids) - len(kept)

    def append(self, effect_id: str, state: EffectState) -> None:
        self.check_append(effect_id, state)
        self._histories[effect_id].append(state)
        if self._max_settled is None:
            return
        if state in SETTLED_STATES:
            self._settled[effect_id] = None
            self._settled.move_to_end(effect_id)
            self._drop_oldest_settled(self._max_settled)
        else:
            self._settled.pop(effect_id, None)

    @property
    def max_settled(self) -> int | None:
        return self._max_settled

    def _forget(self, effect_id: str) -> None:
        del self._histories[effect_id]
        self._meta.pop(effect_id, None)
        self._settled.pop(effect_id, None)

    def _drop_oldest_settled(self, limit: int) -> None:
        while len(self._settled) > limit:
            effect_id, _ = self._settled.popitem(last=False)
            self._forget(effect_id)
            run_key = _call_run_key(effect_id)
            held = self._call_ids.get(run_key) if run_key is not None else None
            if run_key is None or held is None:
                continue
            held.discard(effect_id)
            if not held:
                del self._call_ids[run_key]

    def state_of(self, effect_id: str) -> EffectState | None:
        history = self._histories.get(effect_id)
        return history[-1] if history else None

    def meta_of(self, effect_id: str) -> EffectMeta:
        return self._meta[effect_id]

    def history(self, effect_id: str) -> tuple[EffectState, ...]:
        return tuple(self._histories[effect_id])

    def unfinished(self) -> tuple[str, ...]:
        return tuple(
            effect_id
            for effect_id, history in self._histories.items()
            if history[-1] in UNFINISHED_STATES
        )


@dataclass(frozen=True)
class EffectOutcome:
    effect_id: str
    state: EffectState
    result: bytes | None

    @property
    def succeeded(self) -> bool:
        return self.state is EffectState.CONFIRMED


class MediatedContext(Protocol):
    @property
    def run_id(self) -> str: ...

    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any: ...

    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome: ...


class EffectIds:
    def __init__(self, run_id: str, label: str, *, run_key: str | None = None) -> None:
        if not run_id or not label:
            raise ValueError("core/effects.py: effect_ids: run_id and label must be non-empty")
        key = STABLE_RUN_MARK + effect_id_part(run_id) if run_key is None else run_key
        self._prefix = f"{call_effect_prefix(key)}{effect_id_part(label)}"
        self._count = itertools.count(1)

    def __next__(self) -> GeneratedEffectId:
        return GeneratedEffectId(f"{self._prefix}:{next(self._count)}")


_EFFECT_IDS: "weakref.WeakKeyDictionary[Any, dict[str, EffectIds]]" = weakref.WeakKeyDictionary()
_EFFECT_IDS_LOCK = threading.Lock()


def effect_ids_for(context: Any, label: str) -> EffectIds:
    scope = getattr(context, "effect_id_scope", context)
    run_key = getattr(context, "effect_run_key", None)
    with _EFFECT_IDS_LOCK:
        try:
            per_context = _EFFECT_IDS.setdefault(scope, {})
        except TypeError:
            raise TypeError(
                "core/effects.py: effect_ids_for: context must support weak references"
            ) from None
        effect_ids = per_context.get(label)
        if effect_ids is None:
            effect_ids = per_context[label] = EffectIds(
                context.run_id, label, run_key=run_key if isinstance(run_key, str) else None
            )
        return effect_ids


class ToolOutcomeUnconfirmed(Exception):
    def __init__(self, effect_id: str, state: EffectState, *, module: str) -> None:
        super().__init__(f"{module}: tool: effect '{effect_id}' ended in state {state.value}")
        self.effect_id = effect_id
        self.state = state


def _batch_interface(journal: EffectJournal) -> tuple[JournalWriteMany | None, int]:
    write_many = getattr(journal, "write_many", None)
    max_batch = getattr(journal, "max_batch", 1)
    if not callable(write_many) or type(max_batch) is not int or max_batch < 2:
        return None, 1
    return write_many, max_batch


Lookup = Callable[[str], Awaitable[LookupResult]]
TransitionHook = Callable[[str, Route, EffectState], None]
AsyncTransitionHook = Callable[[str, Route, EffectState], Awaitable[None]]


def _dispatch_limit_of(journal: EffectJournal) -> float | None:
    limit = getattr(journal, "max_dispatch_seconds", None)
    if limit is None:
        return None
    if isinstance(limit, bool) or not isinstance(limit, int | float) or limit <= 0:
        raise ValueError(
            "core/effects.py: max_dispatch_seconds: the journal must declare a positive number"
        )
    return float(limit)


async def _within(pending: Awaitable[bytes], dispatch_by: float | None) -> bytes:
    if dispatch_by is None:
        return await pending
    async with asyncio.timeout(max(0.0, dispatch_by - time.monotonic())):
        return await pending


class ManagedEffect:
    def __init__(
        self,
        kernel: Kernel,
        journal: EffectJournal,
        recovery: Mapping[Route, RecoveryMode],
        *,
        on_transition: TransitionHook | AsyncTransitionHook | None = None,
    ) -> None:
        self._kernel = kernel
        self._journal = journal
        self._recovery = dict(recovery)
        self._on_transition = on_transition
        self._executor_id = f"managed-effect:{secrets.token_hex(16)}"
        self._offload: SerialThread | None = (
            serial_thread_for(journal) if getattr(journal, "blocking", False) is True else None
        )
        self._write_many, self._max_batch = _batch_interface(journal)
        self._dispatch_limit = _dispatch_limit_of(journal)
        self._in_flight: set[str] = set()

    @property
    def executor_id(self) -> str:
        return self._executor_id

    @property
    def journal(self) -> EffectJournal:
        return self._journal

    async def read_journal[R](self, read: Callable[[EffectJournal], R]) -> R:
        return await self._journaled(partial(read, self._journal))

    async def run(
        self, operation: Operation, payload: Snapshot, *, effect_id: str
    ) -> EffectOutcome:
        meta = EffectMeta(
            operation.route,
            operation.payload_digest,
            self._recovery.get(operation.route, RecoveryMode.NONE),
        )
        self._in_flight.add(effect_id)
        try:
            await self._record(JournalWrite(effect_id, EffectState.INTENT_RECORDED, meta))
            await self._transitioned(effect_id, EffectState.INTENT_RECORDED, meta.route)
            return await self._authorize_and_dispatch(operation, payload, effect_id)
        finally:
            self._in_flight.discard(effect_id)

    async def retry(
        self, operation: Operation, payload: Snapshot, *, effect_id: str
    ) -> EffectOutcome:
        state, meta = await self._journaled(lambda: self._read(effect_id))
        retryable = state is EffectState.FAILED or (
            state is EffectState.UNKNOWN and meta.recovery is RecoveryMode.IDEMPOTENT_KEY
        )
        if not retryable:
            raise RetryNotSafe(
                f"core/effects.py: effect: '{effect_id}' in state {state} with recovery "
                f"{meta.recovery} is not safe to retry"
            )
        if operation.payload_digest != meta.payload_digest or operation.route != meta.route:
            raise RetryNotSafe(
                f"core/effects.py: effect: '{effect_id}' retry differs from the intent"
            )
        if state is EffectState.UNKNOWN and not await self._dispatch_settled(effect_id):
            raise RetryNotSafe(
                f"core/effects.py: effect: '{effect_id}' may still be in flight until its "
                "dispatch deadline; retry after it"
            )
        self._in_flight.add(effect_id)
        try:
            return await self._authorize_and_dispatch(operation, payload, effect_id, resume=True)
        finally:
            self._in_flight.discard(effect_id)

    async def reconcile(self, effect_id: str, lookup: Lookup) -> EffectState:
        state, meta = await self._journaled(lambda: self._read(effect_id))
        if state is not EffectState.UNKNOWN or meta.recovery is not RecoveryMode.STATUS_LOOKUP:
            raise RetryNotSafe(
                f"core/effects.py: effect: '{effect_id}' cannot be reconciled from state {state}"
            )
        try:
            found = await lookup(effect_id)
        except Exception:
            return EffectState.UNKNOWN
        if found is LookupResult.NOT_APPLIED and not await self._dispatch_settled(effect_id):
            return EffectState.UNKNOWN
        target = {
            LookupResult.APPLIED: EffectState.CONFIRMED,
            LookupResult.NOT_APPLIED: EffectState.FAILED,
            LookupResult.UNCERTAIN: EffectState.HUMAN_REVIEW,
        }[found]
        await self._append(effect_id, target, meta.route)
        return target

    def recover(self) -> dict[str, EffectState]:
        if inspect.iscoroutinefunction(self._on_transition):
            raise AsyncHookRefused(
                "core/effects.py: recover: the transition hook is asynchronous; "
                "use arecover from a running event loop"
            )
        recovered: dict[str, EffectState] = {}
        hook_failures: list[Exception] = []
        for effect_id in self._journal.unfinished():
            if effect_id in self._in_flight:
                continue
            target = self._close_unfinished(effect_id)
            if target is None:
                continue
            recovered[effect_id] = target
            try:
                self._notify(effect_id, target)
            except Exception as failure:
                hook_failures.append(failure)
        if hook_failures:
            raise hook_failures[0]
        return recovered

    async def arecover(self) -> dict[str, EffectState]:
        recovered: dict[str, EffectState] = {}
        hook_failures: list[Exception] = []
        for effect_id in await self._journaled(self._journal.unfinished):
            if effect_id in self._in_flight:
                continue
            target = await self._journaled(partial(self._close_unfinished, effect_id))
            if target is None:
                continue
            recovered[effect_id] = target
            try:
                if self._on_transition is not None:
                    meta = await self._journaled(partial(self._journal.meta_of, effect_id))
                    await self._transitioned(effect_id, target, meta.route)
            except Exception as failure:
                hook_failures.append(failure)
        if hook_failures:
            raise hook_failures[0]
        return recovered

    async def _authorize_and_dispatch(
        self, operation: Operation, payload: Snapshot, effect_id: str, *, resume: bool = False
    ) -> EffectOutcome:
        executor = f"{self._executor_id}/{operation.run_id}/{effect_id}"
        operation = replace(operation, effect_id=effect_id)
        route = operation.route
        try:
            permit = self._kernel.authorize(operation, executor=executor)
        except Exception:
            if not resume:
                await self._append(effect_id, EffectState.ABANDONED, route)
            raise
        await self._record(JournalWrite(effect_id, EffectState.AUTHORIZED))
        await self._transitioned(effect_id, EffectState.AUTHORIZED, route)
        dispatch_by = (
            None if self._dispatch_limit is None else time.monotonic() + self._dispatch_limit
        )
        await self._record(JournalWrite(effect_id, EffectState.DISPATCHED))
        await self._transitioned(effect_id, EffectState.DISPATCHED, route)
        try:
            pending = await self._kernel.start_awaiting_guards(
                permit.permit_id, payload, executor=executor, dispatch_by=dispatch_by
            )
        except MediationDenied:
            return await self._settle(effect_id, EffectState.FAILED, route)
        except BaseException:
            await self._settle(effect_id, EffectState.UNKNOWN, route)
            raise
        try:
            result = await _within(pending, dispatch_by)
        except (DefinitelyNotExecuted, DeniedBeforeDispatch):
            return await self._settle(effect_id, EffectState.FAILED, route)
        except Exception:
            return await self._settle(effect_id, EffectState.UNKNOWN, route)
        except BaseException:
            await self._settle(effect_id, EffectState.UNKNOWN, route)
            raise
        return await self._settle(effect_id, EffectState.CONFIRMED, route, result)

    async def _settle(
        self, effect_id: str, state: EffectState, route: Route, result: bytes | None = None
    ) -> EffectOutcome:
        try:
            await self._write(JournalWrite(effect_id, state))
        except IllegalTransition:
            raise
        except Exception:
            logging.getLogger(__name__).warning(
                "core/effects.py: effect: '%s' ended %s after dispatch but the journal did not "
                "record it; it stays dispatched and is reported as unknown",
                effect_id,
                state.value,
                exc_info=True,
            )
            return EffectOutcome(effect_id, EffectState.UNKNOWN, None)
        await self._transitioned(effect_id, state, route)
        return EffectOutcome(effect_id, state, result)

    async def _append(self, effect_id: str, state: EffectState, route: Route) -> None:
        await self._write(JournalWrite(effect_id, state))
        await self._transitioned(effect_id, state, route)

    async def _transitioned(self, effect_id: str, state: EffectState, route: Route) -> None:
        if self._on_transition is None:
            return
        pending = self._on_transition(effect_id, route, state)
        if inspect.isawaitable(pending):
            await pending

    def _notify(self, effect_id: str, state: EffectState) -> Awaitable[None] | None:
        if self._on_transition is None:
            return None
        route = self._journal.meta_of(effect_id).route
        result = self._on_transition(effect_id, route, state)
        return result if inspect.isawaitable(result) else None

    async def _dispatch_settled(self, effect_id: str) -> bool:
        settled = getattr(self._journal, "dispatch_settled", None)
        if settled is None:
            return True
        return bool(await self._journaled(partial(settled, effect_id)))

    def _read(self, effect_id: str) -> tuple[EffectState | None, EffectMeta]:
        return self._journal.state_of(effect_id), self._journal.meta_of(effect_id)

    def _close_unfinished(self, effect_id: str) -> EffectState | None:
        current = self._journal.state_of(effect_id)
        if current not in UNFINISHED_STATES:
            return None
        target = EffectState.UNKNOWN if current is EffectState.DISPATCHED else EffectState.ABANDONED
        try:
            self._journal.append(effect_id, target)
        except IllegalTransition:
            if self._journal.state_of(effect_id) in UNFINISHED_STATES:
                raise
            return None
        return target

    async def _journaled[R](self, work: Callable[[], R]) -> R:
        if self._offload is None:
            return work()
        try:
            return await self._offload.call(work)
        except WorkAbandoned as error:
            raise JournalUnavailable(f"core/effects.py: journal: {error}") from error

    def _write_one(self, write: JournalWrite) -> None:
        if write.meta is not None:
            self._journal.begin(write.effect_id, write.meta)
        else:
            self._journal.append(write.effect_id, write.state)

    async def _write(self, write: JournalWrite) -> None:
        if self._offload is None or self._write_many is None:
            await self._journaled(partial(self._write_one, write))
            return
        try:
            await self._offload.call_grouped(self._write_many, write, limit=self._max_batch)
        except WorkAbandoned as error:
            raise JournalUnavailable(f"core/effects.py: journal: {error}") from error

    async def _record(self, write: JournalWrite) -> None:
        try:
            await self._write(write)
        except (IllegalTransition, JournalUnavailable):
            raise
        except Exception as error:
            raise JournalUnavailable(f"core/effects.py: journal: {error}") from error
