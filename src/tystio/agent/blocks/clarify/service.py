from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from tystio.agent.blocks.common import is_empty


@dataclass(frozen=True)
class Slot:
    name: str
    question: str


@dataclass(frozen=True)
class Clarification:
    missing: tuple[str, ...]
    questions: tuple[str, ...]

    @property
    def needed(self) -> bool:
        return bool(self.missing)


def questions_for_missing(
    required: Sequence[Slot], filled: Mapping[str, object], limit: int
) -> Clarification:
    missing = [slot for slot in required if is_empty(filled.get(slot.name))]
    return Clarification(
        tuple(slot.name for slot in missing),
        tuple(slot.question for slot in missing[:limit]),
    )
