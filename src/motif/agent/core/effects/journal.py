from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from motif.agent.core.effects.ids import generation_id
from motif.agent.core.effects.state import (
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


@runtime_checkable
class BlockingJournal(Protocol):
    """A journal whose calls block; ``blocking = True`` moves them to one serial thread."""

    @property
    def blocking(self) -> bool: ...


@runtime_checkable
class DurableJournal(Protocol):
    """A journal that says whether it keeps effects across a restart in ``durable``."""

    @property
    def durable(self) -> bool: ...


@runtime_checkable
class ProcessLocalJournal(Protocol):
    """A journal only this process writes; ``process_local = True`` lets it reclaim slots."""

    @property
    def process_local(self) -> bool: ...


@runtime_checkable
class BatchingJournal(Protocol):
    """A blocking journal that commits up to ``max_batch`` writes at once."""

    @property
    def max_batch(self) -> int: ...

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]: ...


@runtime_checkable
class DeadlineJournal(Protocol):
    """A journal that gives every dispatch ``max_dispatch_seconds``; None sets no deadline."""

    @property
    def max_dispatch_seconds(self) -> float | None: ...


@runtime_checkable
class SettlingJournal(Protocol):
    """A journal that knows whether a dispatch may still be running elsewhere."""

    def dispatch_settled(self, effect_id: str) -> bool: ...


@runtime_checkable
class CallDiscardingJournal(Protocol):
    """A journal that forgets the settled per-call effects of a finished run."""

    def discard_settled_calls(self, run_key: str) -> int: ...


def is_blocking(journal: object) -> bool:
    """True only when the journal declares ``blocking = True``; undeclared means non-blocking."""
    return isinstance(journal, BlockingJournal) and journal.blocking is True


def is_volatile(journal: object) -> bool:
    """True only when the journal declares ``durable = False``; undeclared means durable."""
    return isinstance(journal, DurableJournal) and journal.durable is False


def is_process_local(journal: object) -> bool:
    """True only when the journal declares ``process_local = True``; undeclared means shared."""
    return isinstance(journal, ProcessLocalJournal) and journal.process_local is True


def batch_writer(journal: object) -> tuple[JournalWriteMany | None, int]:
    """The journal's ``write_many`` and batch size, or (None, 1) unless it batches two or more."""
    if not isinstance(journal, BatchingJournal):
        return None, 1
    write_many, max_batch = journal.write_many, journal.max_batch
    declared: object = write_many
    if not callable(declared) or type(max_batch) is not int or max_batch < 2:
        return None, 1
    return write_many, max_batch


def dispatch_limit_of(journal: object) -> float | None:
    """The declared dispatch deadline in seconds; None when the journal declares none."""
    if not isinstance(journal, DeadlineJournal):
        return None
    limit: object = journal.max_dispatch_seconds
    if limit is None:
        return None
    if isinstance(limit, bool) or not isinstance(limit, int | float) or limit <= 0:
        raise ValueError(
            f"{MODULE}: max_dispatch_seconds: the journal must declare a positive number"
        )
    return float(limit)


def settlement_check(journal: object) -> Callable[[str], object] | None:
    """The journal's ``dispatch_settled``; None means every dispatch counts as settled."""
    if not isinstance(journal, SettlingJournal):
        return None
    return journal.dispatch_settled


def discard_settled_calls(journal: object, run_key: str) -> int:
    """Forget the settled per-call effects of ``run_key``; 0 when the journal keeps them."""
    if not isinstance(journal, CallDiscardingJournal):
        return 0
    return journal.discard_settled_calls(run_key)


@dataclass(frozen=True)
class EffectSlot:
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
    "CallDiscardingJournal",
    "DeadlineJournal",
    "DurableJournal",
    "EffectJournal",
    "EffectMeta",
    "EffectSlot",
    "JournalWrite",
    "ProcessLocalJournal",
    "SettlingJournal",
    "batch_writer",
    "discard_settled_calls",
    "dispatch_limit_of",
    "effect_slot",
    "is_blocking",
    "is_process_local",
    "is_volatile",
    "settlement_check",
]
