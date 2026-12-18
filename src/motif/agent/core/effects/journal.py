import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from motif.agent.core.checks import (
    DeclarationError,
    declared_callable,
    declared_member,
    require_nonempty_text,
)
from motif.agent.core.effects.errors import IllegalTransition
from motif.agent.core.effects.ids import generation_id
from motif.agent.core.effects.state import (
    LEGAL_TRANSITIONS,
    EffectCertainty,
    EffectState,
    RecoveryMode,
    certainty_of,
    restartable,
)
from motif.agent.core.mediation.kernel import Route

MODULE = "core/effects/journal.py"


@dataclass(frozen=True)
class EffectMeta:
    route: Route
    payload_digest: str
    recovery: RecoveryMode

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "payload_digest", self.payload_digest)


def require_legal_transition(
    module: str, effect_id: str, current: EffectState, state: EffectState
) -> None:
    """Refuse a journal write that does not follow LEGAL_TRANSITIONS from ``current``."""
    if state not in LEGAL_TRANSITIONS[current]:
        raise IllegalTransition(
            f"{module}: effect: '{effect_id}' cannot go from {current} to {state}"
        )


class EffectJournal(Protocol):
    """The base contract; the optional capabilities below are read only by journal_traits."""

    durable: bool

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

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "effect_id", self.effect_id)


JournalWriteMany = Callable[[Sequence[JournalWrite]], Sequence[Exception | None]]


class BlockingJournal(Protocol):
    """Its calls block, so the core runs them on one serial thread per journal."""

    blocking: bool


class ProcessLocalJournal(Protocol):
    """``process_local = True``: no other process writes it; undeclared means shared."""

    process_local: bool


class OwnedJournal(Protocol):
    """Names the process that opened it, so a forked process is refused."""

    @property
    def owner_pid(self) -> int: ...


class BatchingJournal(Protocol):
    """Writes up to ``max_batch`` records in one call."""

    @property
    def max_batch(self) -> int: ...

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]: ...


class DispatchDeadlineJournal(Protocol):
    """A dispatch older than ``max_dispatch_seconds`` may be taken over by another process."""

    max_dispatch_seconds: float


class SettlementTrackingJournal(Protocol):
    """Knows whether a dispatch has settled, so a shared journal never runs an effect twice."""

    def dispatch_settled(self, effect_id: str) -> bool: ...


class SettledCallsDiscarding(Protocol):
    """Forgets the settled per-call effects of a run when the run ends."""

    def discard_settled_calls(self, run_key: str) -> int: ...


class ClosableJournal(Protocol):
    """Holds a resource the runtime closes when it closes."""

    def close(self) -> None: ...


@dataclass(frozen=True)
class JournalTraits:
    durable: bool
    blocking: bool
    process_local: bool
    declares_process_locality: bool
    owner_pid: int | None
    write_many: JournalWriteMany | None
    max_batch: int
    dispatch_limit: float | None
    settled: Callable[[str], object] | None
    discard_settled_calls: Callable[[str], int] | None
    close: Callable[[], object] | None


class JournalContractError(DeclarationError):
    """A journal declares a capability member with a value the core cannot use."""


def _refuse(journal: object, member: str, need: str) -> JournalContractError:
    return JournalContractError(
        f"{MODULE}: {member}: {type(journal).__name__} declares {member}, which must be {need}"
    )


def _declared[T](journal: object, member: str, kind: type[T], need: str) -> T | None:
    try:
        return declared_member(MODULE, journal, member, kind=kind, need=need)
    except DeclarationError as error:
        raise JournalContractError(str(error)) from None


def _declared_callable(journal: object, member: str) -> Callable[..., Any] | None:
    try:
        return declared_callable(MODULE, journal, member)
    except DeclarationError as error:
        raise JournalContractError(str(error)) from None


def journal_traits(journal: object) -> JournalTraits:
    """Every capability the journal declares, refusing a declared member of the wrong type."""
    # Why: getattr, not a runtime-checkable isinstance, so that a forwarding proxy keeps the
    # capabilities of the journal it wraps; isinstance reads members statically and misses them.
    durable = _declared(journal, "durable", bool, "True or False")
    if durable is None:
        raise _refuse(journal, "durable", "declared as True or False")
    process_local = _declared(journal, "process_local", bool, "True or False")
    owner_pid = _declared(journal, "owner_pid", int, "an int")
    write_many = _declared_callable(journal, "write_many")
    max_batch = 1
    if write_many is not None:
        declared_batch = getattr(journal, "max_batch", None)
        if type(declared_batch) is not int or declared_batch < 1:
            raise _refuse(journal, "max_batch", "an int of at least 1 beside write_many")
        max_batch = declared_batch
    dispatch_limit: float | None = None
    limit = getattr(journal, "max_dispatch_seconds", None)
    if limit is not None:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int | float)
            or not 0 < limit < math.inf
        ):
            raise _refuse(journal, "max_dispatch_seconds", "a positive finite number")
        dispatch_limit = float(limit)
    settled = _declared_callable(journal, "dispatch_settled")
    discard = _declared_callable(journal, "discard_settled_calls")
    return JournalTraits(
        durable=durable,
        blocking=_declared(journal, "blocking", bool, "True or False") is True,
        process_local=process_local is True,
        declares_process_locality=process_local is not None,
        owner_pid=owner_pid,
        write_many=write_many if max_batch > 1 else None,
        max_batch=max_batch,
        dispatch_limit=dispatch_limit,
        settled=settled,
        discard_settled_calls=discard,
        close=_declared_callable(journal, "close"),
    )


@dataclass(frozen=True)
class EffectSlot:
    base_id: str
    generation: int
    state: EffectState | None
    history: tuple[EffectState, ...]

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "base_id", self.base_id)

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


def effect_slot(journal: EffectJournal, base_id: str) -> EffectSlot:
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


def _intent_of(journal: EffectJournal, effect_id: str) -> tuple[Route, str]:
    meta = journal.meta_of(effect_id)
    return meta.route, meta.payload_digest


__all__ = [
    "BatchingJournal",
    "BlockingJournal",
    "ClosableJournal",
    "DispatchDeadlineJournal",
    "EffectJournal",
    "EffectMeta",
    "EffectSlot",
    "JournalContractError",
    "JournalTraits",
    "JournalWrite",
    "OwnedJournal",
    "ProcessLocalJournal",
    "SettledCallsDiscarding",
    "SettlementTrackingJournal",
    "effect_slot",
    "journal_traits",
    "require_legal_transition",
]
