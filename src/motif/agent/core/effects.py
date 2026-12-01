import asyncio
import inspect
import itertools
import logging
import os
import secrets
import threading
import time
import weakref
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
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


class EffectCertainty(StrEnum):
    NOT_EXECUTED = "not_executed"
    IN_PROGRESS = "in_progress"
    FAILED = "failed"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


class IllegalTransition(Exception): ...


class EffectRecordExists(IllegalTransition):
    def __init__(
        self,
        effect_id: str,
        *,
        journal_id: str,
        state: EffectState | None,
        certainty: EffectCertainty,
    ) -> None:
        shown = "none" if state is None else state.value
        # Callers that look the state up again by effect_id would read an older generation,
        # so the "already has a record" wording is kept only when the id is the journal id.
        recorded = (
            "already has a record"
            if journal_id == effect_id
            else f"is recorded in a later generation '{journal_id}'"
        )
        super().__init__(
            f"core/effects.py: effect: '{effect_id}' {recorded} in state {shown} "
            f"({certainty.value})"
        )
        self.effect_id = effect_id
        self.journal_id = journal_id
        self.state = state
        self.certainty = certainty


class AsyncHookRefused(Exception): ...


class JournalUnavailable(Exception):
    effect_id: str | None = None
    certainty: "EffectCertainty | None" = None

    @property
    def retry_safe(self) -> bool:
        return self.certainty == EffectCertainty.NOT_EXECUTED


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
PRE_DISPATCH_STATES = frozenset({EffectState.INTENT_RECORDED, EffectState.AUTHORIZED})
UNCERTAIN_STATES = frozenset({EffectState.UNKNOWN, EffectState.HUMAN_REVIEW})
GENERATION_SEPARATOR = "#"


def may_have_executed(history: Iterable[EffectState]) -> bool:
    """True when an attempt may have reached the remote side and no later evidence settled it.

    DISPATCHED, UNKNOWN and HUMAN_REVIEW keep the effect uncertain; CONFIRMED means it ran;
    FAILED is written only with trustworthy evidence that it did not, so it clears the doubt.
    """
    uncertain = False
    for state in history:
        if state is EffectState.FAILED:
            uncertain = False
        elif state not in PRE_DISPATCH_STATES and state is not EffectState.ABANDONED:
            uncertain = True
    return uncertain


def _settled_before_attempt(history: Sequence[EffectState]) -> EffectState | None:
    for state in reversed(history):
        if state not in PRE_DISPATCH_STATES:
            return state
    return None


def closing_path(history: Sequence[EffectState]) -> tuple[EffectState, ...]:
    """The legal transitions recovery appends to close an unfinished record.

    The decision reads the whole history, not only the current state: a retry that stopped
    before its own dispatch still carries the doubt of the attempt before it (UNKNOWN), or its
    evidence of non-execution (FAILED). Only a record that never dispatched is ABANDONED.
    """
    if not history:
        return ()
    current = history[-1]
    if current is EffectState.DISPATCHED:
        return (EffectState.UNKNOWN,)
    if current not in PRE_DISPATCH_STATES:
        return ()
    before = _settled_before_attempt(history)
    if before in UNCERTAIN_STATES:
        return (EffectState.DISPATCHED, EffectState.UNKNOWN)
    if before is EffectState.FAILED:
        return (EffectState.DISPATCHED, EffectState.FAILED)
    return (EffectState.ABANDONED,)


def restartable(history: Sequence[EffectState]) -> bool:
    """A record that closed without ever being dispatched may start again in a new generation."""
    return (
        bool(history)
        and history[-1] is EffectState.ABANDONED
        and EffectState.DISPATCHED not in history
    )


def certainty_of(history: Sequence[EffectState]) -> EffectCertainty:
    if not history:
        return EffectCertainty.NOT_EXECUTED
    current = history[-1]
    if current is EffectState.CONFIRMED:
        return EffectCertainty.CONFIRMED
    if current is EffectState.FAILED:
        return EffectCertainty.FAILED
    if current is EffectState.ABANDONED:
        if EffectState.DISPATCHED not in history:
            return EffectCertainty.NOT_EXECUTED
        return (
            EffectCertainty.UNKNOWN if may_have_executed(history[:-1]) else EffectCertainty.FAILED
        )
    if current in PRE_DISPATCH_STATES:
        if _settled_before_attempt(history) in UNCERTAIN_STATES:
            return EffectCertainty.UNKNOWN
        return EffectCertainty.IN_PROGRESS
    return EffectCertainty.UNKNOWN


STATE_CERTAINTY: Mapping[EffectState, EffectCertainty] = {
    EffectState.INTENT_RECORDED: EffectCertainty.IN_PROGRESS,
    EffectState.AUTHORIZED: EffectCertainty.IN_PROGRESS,
    EffectState.DISPATCHED: EffectCertainty.IN_PROGRESS,
    EffectState.ABANDONED: EffectCertainty.NOT_EXECUTED,
    EffectState.FAILED: EffectCertainty.FAILED,
    EffectState.CONFIRMED: EffectCertainty.CONFIRMED,
    EffectState.UNKNOWN: EffectCertainty.UNKNOWN,
    EffectState.HUMAN_REVIEW: EffectCertainty.UNKNOWN,
}


def certainty_of_state(state: EffectState) -> EffectCertainty:
    """The certainty of an effect known only by its latest state.

    Use ``certainty_of(history)`` when the history is at hand: it can tell an ABANDONED
    record that was dispatched before (still uncertain) from one that never ran. From the
    state alone a pending record is IN_PROGRESS, since another worker may be dispatching it.
    """
    return STATE_CERTAINTY[state]


RESOLUTION_TARGETS = (EffectState.CONFIRMED, EffectState.FAILED, EffectState.HUMAN_REVIEW)


def generation_id(base_id: str, generation: int) -> str:
    return base_id if generation == 0 else f"{base_id}{GENERATION_SEPARATOR}{generation}"


@dataclass(frozen=True)
class EffectSlot:
    """The latest generation recorded for an effect id, and whether a new one may start."""

    base_id: str
    generation: int
    state: EffectState | None
    history: tuple[EffectState, ...]

    @property
    def journal_id(self) -> str:
        return generation_id(self.base_id, self.generation)

    @property
    def restartable(self) -> bool:
        return restartable(self.history)

    @property
    def next_id(self) -> str:
        return generation_id(self.base_id, self.generation + 1)

    @property
    def certainty(self) -> EffectCertainty:
        return certainty_of(self.history)


def effect_slot(journal: "EffectJournal", base_id: str) -> EffectSlot:
    """The latest generation of ``base_id``; generations must share the base's intent.

    A successor whose route or payload differs from the base is not part of the chain (an
    unrelated id that happens to end in ``#N``), so the walk stops before it.
    """
    state = journal.state_of(base_id)
    if state is None:
        return EffectSlot(base_id, 0, None, ())
    intent = _intent_of(journal, base_id)
    generation = 0
    while True:
        candidate = generation_id(base_id, generation + 1)
        successor = journal.state_of(candidate)
        if successor is None or _intent_of(journal, candidate) != intent:
            break
        generation, state = generation + 1, successor
    latest = generation_id(base_id, generation)
    return EffectSlot(base_id, generation, state, journal.history(latest))


def _intent_of(journal: "EffectJournal", effect_id: str) -> tuple[Route, str]:
    meta = journal.meta_of(effect_id)
    return meta.route, meta.payload_digest


def is_process_local(journal: object) -> bool:
    return getattr(journal, "process_local", False) is True


_IN_FLIGHT: "weakref.WeakKeyDictionary[Any, Counter[str]]" = weakref.WeakKeyDictionary()
_IN_FLIGHT_LOCK = threading.Lock()


def _in_flight_for(journal: object) -> "Counter[str]":
    with _IN_FLIGHT_LOCK:
        try:
            return _IN_FLIGHT.setdefault(journal, Counter())
        except TypeError:
            return Counter()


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
    process_local = True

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

    def _in_generation_chain(self, effect_id: str) -> bool:
        """A record that has, or is, a later generation stays: forgetting it would let the
        chain be walked from the wrong place and an uncertain effect be started again."""
        return GENERATION_SEPARATOR in effect_id or (generation_id(effect_id, 1) in self._histories)

    def _forget(self, effect_id: str) -> None:
        del self._histories[effect_id]
        self._meta.pop(effect_id, None)
        self._settled.pop(effect_id, None)

    def _drop_oldest_settled(self, limit: int) -> None:
        while len(self._settled) > limit:
            effect_id, _ = self._settled.popitem(last=False)
            if self._in_generation_chain(effect_id):
                continue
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
    cause: BaseException | None = field(default=None, compare=False, repr=False)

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


def _certainty_before(prior: EffectState | None) -> EffectCertainty:
    if prior is None:
        return EffectCertainty.NOT_EXECUTED
    return EffectCertainty.FAILED if prior is EffectState.FAILED else EffectCertainty.UNKNOWN


def _annotate(error: JournalUnavailable, effect_id: str, certainty: EffectCertainty) -> None:
    error.effect_id = effect_id
    error.certainty = certainty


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
        self._in_flight = _in_flight_for(journal)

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
        held = [effect_id]
        self._in_flight[effect_id] += 1
        try:
            journal_id = await self._begin(effect_id, meta, held)
            await self._transitioned(journal_id, EffectState.INTENT_RECORDED, meta.route)
            outcome = await self._authorize_and_dispatch(operation, payload, journal_id)
        finally:
            for held_id in held:
                self._release(held_id)
        return outcome if journal_id == effect_id else replace(outcome, effect_id=effect_id)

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
        self._in_flight[effect_id] += 1
        try:
            return await self._authorize_and_dispatch(operation, payload, effect_id, prior=state)
        finally:
            self._release(effect_id)

    async def latest_slot(self, effect_id: str) -> EffectSlot:
        """The latest generation recorded for ``effect_id`` (``id``, ``id#1``, ...)."""
        return await self._journaled(partial(effect_slot, self._journal, effect_id))

    async def resolve(self, effect_id: str, target: EffectState) -> tuple[str, EffectState]:
        """Record an operator decision for an UNKNOWN effect; the one rule for manual settling.

        Acts on the latest generation of ``effect_id`` and returns its journal id with the new
        state. ``target`` is CONFIRMED, FAILED or HUMAN_REVIEW. Raises ``RetryNotSafe`` and
        changes nothing when the record is not UNKNOWN, is being dispatched right now, or
        ``target`` is FAILED before the dispatch deadline has passed.
        """
        if target not in RESOLUTION_TARGETS:
            raise ValueError(
                f"core/effects.py: resolve: target must be one of {RESOLUTION_TARGETS}"
            )
        slot = await self.latest_slot(effect_id)
        journal_id = slot.journal_id
        if slot.state is not EffectState.UNKNOWN or self._in_flight[journal_id] > 0:
            raise RetryNotSafe(
                f"core/effects.py: effect: '{journal_id}' in state {slot.state} cannot be "
                "resolved; only an unknown effect that is not being retried can"
            )
        if target is EffectState.FAILED and not await self._dispatch_settled(journal_id):
            raise RetryNotSafe(
                f"core/effects.py: effect: '{journal_id}' may still be in flight until its "
                "dispatch deadline"
            )
        meta = await self._journaled(partial(self._journal.meta_of, journal_id))
        await self._append(journal_id, target, meta.route)
        return journal_id, target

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
            if self._in_flight[effect_id] > 0:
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
            if self._in_flight[effect_id] > 0:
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

    async def _begin(self, effect_id: str, meta: EffectMeta, held: list[str]) -> str:
        try:
            await self._record(JournalWrite(effect_id, EffectState.INTENT_RECORDED, meta))
            return effect_id
        except EffectRecordExists:
            raise
        except IllegalTransition:
            pass
        except JournalUnavailable as error:
            _annotate(error, effect_id, EffectCertainty.NOT_EXECUTED)
            raise
        slot, abandoned = await self._journaled(partial(self._claim_generation, effect_id, meta))
        if abandoned:
            await self._transitioned(slot.journal_id, EffectState.ABANDONED, meta.route)
        journal_id = slot.next_id
        held.append(journal_id)
        self._in_flight[journal_id] += 1
        try:
            await self._record(JournalWrite(journal_id, EffectState.INTENT_RECORDED, meta))
        except EffectRecordExists:
            raise
        except IllegalTransition as error:
            raise EffectRecordExists(
                effect_id,
                journal_id=journal_id,
                state=EffectState.INTENT_RECORDED,
                certainty=EffectCertainty.IN_PROGRESS,
            ) from error
        except JournalUnavailable as error:
            _annotate(error, effect_id, EffectCertainty.NOT_EXECUTED)
            raise
        return journal_id

    def _claim_generation(self, effect_id: str, meta: EffectMeta) -> tuple[EffectSlot, bool]:
        """Decide, on the journal's thread, whether a recorded effect id may start again.

        Only a record that never dispatched starts again, in a new generation ``id#N``, so the
        remote side never saw the earlier key. A pending record of a process-local journal that
        no caller in this process holds is closed as ABANDONED first (it never dispatched: its
        DISPATCHED write never landed). Shared journals leave pending records to their lease
        and to ``recover``. Everything else conflicts.
        """
        slot = effect_slot(self._journal, effect_id)
        conflict = EffectRecordExists(
            effect_id, journal_id=slot.journal_id, state=slot.state, certainty=slot.certainty
        )
        if slot.state is None:
            raise conflict
        recorded = self._journal.meta_of(slot.journal_id)
        if recorded.route != meta.route or recorded.payload_digest != meta.payload_digest:
            raise conflict
        if slot.restartable:
            return slot, False
        holders = self._in_flight[slot.journal_id] - (slot.journal_id == effect_id)
        if (
            closing_path(slot.history) != (EffectState.ABANDONED,)
            or not is_process_local(self._journal)
            or holders > 0
        ):
            raise conflict
        self._journal.append(slot.journal_id, EffectState.ABANDONED)
        return slot, True

    def _release(self, effect_id: str) -> None:
        self._in_flight[effect_id] -= 1
        if self._in_flight[effect_id] <= 0:
            del self._in_flight[effect_id]

    async def _authorize_and_dispatch(
        self,
        operation: Operation,
        payload: Snapshot,
        effect_id: str,
        *,
        prior: EffectState | None = None,
    ) -> EffectOutcome:
        executor = f"{self._executor_id}/{operation.run_id}/{effect_id}"
        operation = replace(operation, effect_id=effect_id)
        route = operation.route
        before = _certainty_before(prior)
        not_applied = EffectState.UNKNOWN if prior in UNCERTAIN_STATES else EffectState.FAILED
        try:
            permit = self._kernel.authorize(operation, executor=executor)
        except Exception:
            if prior is None:
                await self._abandon_after_denial(effect_id, route)
            raise
        await self._record_before_dispatch(effect_id, EffectState.AUTHORIZED, before)
        await self._transitioned(effect_id, EffectState.AUTHORIZED, route)
        dispatch_by = (
            None if self._dispatch_limit is None else time.monotonic() + self._dispatch_limit
        )
        await self._record_before_dispatch(effect_id, EffectState.DISPATCHED, before)
        await self._transitioned(effect_id, EffectState.DISPATCHED, route)
        try:
            pending = await self._kernel.start_awaiting_guards(
                permit.permit_id, payload, executor=executor, dispatch_by=dispatch_by
            )
        except MediationDenied as denial:
            return await self._settle(effect_id, not_applied, route, cause=denial)
        except BaseException as error:
            await self._settle(effect_id, EffectState.UNKNOWN, route, cause=error)
            raise
        try:
            result = await _within(pending, dispatch_by)
        except (DefinitelyNotExecuted, DeniedBeforeDispatch) as refusal:
            return await self._settle(effect_id, not_applied, route, cause=refusal)
        except Exception as error:
            return await self._settle(effect_id, EffectState.UNKNOWN, route, cause=error)
        except BaseException as error:
            await self._settle(effect_id, EffectState.UNKNOWN, route, cause=error)
            raise
        return await self._settle(effect_id, EffectState.CONFIRMED, route, result)

    async def _abandon_after_denial(self, effect_id: str, route: Route) -> None:
        try:
            await self._write(JournalWrite(effect_id, EffectState.ABANDONED))
        except IllegalTransition:
            raise
        except Exception:
            logging.getLogger(__name__).warning(
                "core/effects.py: effect: '%s' was refused before dispatch but the journal did "
                "not record it as abandoned; recovery closes it",
                effect_id,
                exc_info=True,
            )
            return
        await self._transitioned(effect_id, EffectState.ABANDONED, route)

    async def _record_before_dispatch(
        self, effect_id: str, state: EffectState, certainty: EffectCertainty
    ) -> None:
        try:
            await self._record(JournalWrite(effect_id, state))
        except JournalUnavailable as error:
            _annotate(error, effect_id, certainty)
            raise

    async def _settle(
        self,
        effect_id: str,
        state: EffectState,
        route: Route,
        result: bytes | None = None,
        *,
        cause: BaseException | None = None,
    ) -> EffectOutcome:
        try:
            await self._write(JournalWrite(effect_id, state))
        except IllegalTransition:
            raise
        except Exception as failure:
            logging.getLogger(__name__).warning(
                "core/effects.py: effect: '%s' ended %s after dispatch but the journal did not "
                "record it; it stays dispatched and is reported as unknown",
                effect_id,
                state.value,
                exc_info=True,
            )
            return EffectOutcome(effect_id, EffectState.UNKNOWN, None, cause=failure)
        await self._transitioned(effect_id, state, route)
        return EffectOutcome(effect_id, state, result, cause=cause)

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
        history = self._journal.history(effect_id)
        path = closing_path(history)
        if not path:
            return None
        expected = history[-1]
        for state in path:
            try:
                self._journal.append(effect_id, state)
            except IllegalTransition:
                if self._journal.state_of(effect_id) is expected:
                    raise
                return None
            expected = state
        return path[-1]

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
