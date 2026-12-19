from dataclasses import dataclass

from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.kernel.effects.ids import generation_id
from tystio.agent.kernel.effects.state import (
    EffectCertainty,
    EffectState,
    certainty_of,
    restartable,
)
from tystio.agent.kernel.operation import Route
from tystio.agent.ports.journal import EffectJournal

MODULE = "_internal/runtime/effects/slot.py"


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


__all__ = ["EffectSlot", "effect_slot"]
