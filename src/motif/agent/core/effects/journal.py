import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from motif.agent.core.checks import require_nonempty_text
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
    """``durable`` is required; optional members are read with getattr by the helpers below."""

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


def is_blocking(journal: object) -> bool:
    """True only when the journal declares ``blocking = True``; undeclared means non-blocking."""
    return getattr(journal, "blocking", False) is True


def is_volatile(journal: object) -> bool:
    """True unless the journal declares ``durable = True``; undeclared is not durable."""
    return getattr(journal, "durable", False) is not True


def declares_durability(journal: object) -> bool:
    """Whether the journal sets ``durable`` to a bool; the runtime refuses one that does not."""
    return type(getattr(journal, "durable", None)) is bool


def is_process_local(journal: object) -> bool:
    """True only when the journal declares ``process_local = True``; undeclared means shared."""
    return getattr(journal, "process_local", False) is True


def declares_process_locality(journal: object) -> bool:
    """Whether the journal declares ``process_local`` at all, True or False."""
    return hasattr(journal, "process_local")


def declares_dispatch_limit(journal: object) -> bool:
    """Whether the journal sets ``max_dispatch_seconds``, before it is checked as a number."""
    return getattr(journal, "max_dispatch_seconds", None) is not None


def owner_pid_of(journal: object) -> int | None:
    """The process that opened a process-local journal, or None when it declares none."""
    owner = getattr(journal, "owner_pid", None)
    return owner if type(owner) is int else None


def batch_writer(journal: object) -> tuple[JournalWriteMany | None, int]:
    """The journal's ``write_many`` and batch size, or (None, 1) unless it batches two or more."""
    write_many = getattr(journal, "write_many", None)
    max_batch = getattr(journal, "max_batch", 1)
    if not callable(write_many) or type(max_batch) is not int or max_batch < 2:
        return None, 1
    return write_many, max_batch


def dispatch_limit_of(journal: object) -> float | None:
    """The declared dispatch deadline in seconds; None when the journal declares none."""
    limit = getattr(journal, "max_dispatch_seconds", None)
    if limit is None:
        return None
    if isinstance(limit, bool) or not isinstance(limit, int | float) or not 0 < limit < math.inf:
        raise ValueError(
            f"{MODULE}: max_dispatch_seconds: the journal must declare a positive finite number"
        )
    return float(limit)


def settlement_check(journal: object) -> Callable[[str], object] | None:
    """The journal's ``dispatch_settled``; None means every dispatch counts as settled."""
    settled = getattr(journal, "dispatch_settled", None)
    return settled if callable(settled) else None


def discard_settled_calls(journal: object, run_key: str) -> int:
    """Forget the settled per-call effects of ``run_key``; 0 when the journal keeps them."""
    discard = getattr(journal, "discard_settled_calls", None)
    if not callable(discard):
        return 0
    discarded: object = discard(run_key)
    return discarded if type(discarded) is int else 0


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
    "EffectJournal",
    "EffectMeta",
    "EffectSlot",
    "JournalWrite",
    "batch_writer",
    "declares_dispatch_limit",
    "declares_durability",
    "declares_process_locality",
    "discard_settled_calls",
    "dispatch_limit_of",
    "effect_slot",
    "is_blocking",
    "is_process_local",
    "is_volatile",
    "owner_pid_of",
    "require_legal_transition",
    "settlement_check",
]
