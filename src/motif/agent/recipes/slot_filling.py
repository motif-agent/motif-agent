from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from motif.agent.blocks.citations import comparable_text
from motif.agent.blocks.clarify import Clarification, Slot, clarify
from motif.agent.blocks.common import comparable
from motif.agent.blocks.extract import EntityType, extract
from motif.agent.blocks.extract.block import types_of
from motif.agent.blocks.repository.model import ModelProvider
from motif.agent.blocks.track_state import DialogueState, track_state
from motif.agent.sdk import Context, block

__all__ = ["Reader", "SlotTurn", "UnresolvedReason", "fill_slots"]

MODULE = "recipes/slot_filling.py"

type Reader = Callable[[Context, str], Awaitable[Any]]
UnresolvedReason = Literal["conflicting_values", "unreadable"]


@dataclass(frozen=True)
class SlotTurn:
    state: DialogueState
    updated: Mapping[str, Any]
    unresolved: Mapping[str, UnresolvedReason]
    clarification: Clarification

    @property
    def complete(self) -> bool:
        return not self.clarification.needed

    @property
    def questions(self) -> tuple[str, ...]:
        return self.clarification.questions

    @property
    def slots(self) -> Mapping[str, Any]:
        return self.state.slots


def require_consistent_arguments(
    fields: Sequence[EntityType],
    required: Sequence[Slot],
    model: ModelProvider | None,
    readers: Mapping[str, Reader],
    limit: int,
) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f"{MODULE}: limit: must be at least 1")
    names = {field.name for field in fields}
    if not names or len(names) != len(fields):
        raise ValueError(f"{MODULE}: fields: give at least one field and unique names")
    if isinstance(required, Slot) or not {slot.name for slot in required} <= names:
        raise ValueError(f"{MODULE}: required: every slot must name one of the fields")
    if not set(readers) <= names:
        raise ValueError(f"{MODULE}: readers: name a slot that is not one of the fields")
    if not all(callable(reader) for reader in readers.values()):
        raise ValueError(f"{MODULE}: readers: every reader must be an async function")
    if model is None and not any(field.patterns for field in fields):
        raise ValueError(
            f"{MODULE}: model: give a model, or patterns on the fields, to find slot values"
        )


def distinct(texts: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(comparable(comparable_text(text)) for text in texts))


def asked_first(required: Sequence[Slot], unresolved: Mapping[str, str]) -> list[Slot]:
    return [slot for slot in required if slot.name in unresolved] + [
        slot for slot in required if slot.name not in unresolved
    ]


@block(
    role="slot_filling",
    description="Fill conversation slots from one message and ask for what is still missing",
)
async def fill_slots(
    ctx: Context,
    message: str,
    state: DialogueState,
    *,
    fields: Sequence[EntityType | str],
    required: Sequence[Slot],
    model: ModelProvider | None = None,
    readers: Mapping[str, Reader] | None = None,
    limit: int = 1,
    attempts: int = 2,
) -> SlotTurn:
    types = types_of(fields)
    readers = readers or {}
    require_consistent_arguments(types, required, model, readers, limit)
    found = await extract(ctx, message, types, model=model, attempts=attempts)
    updates: dict[str, Any] = {}
    unresolved: dict[str, UnresolvedReason] = {}
    for field in types:
        texts = list(
            dict.fromkeys(
                comparable(comparable_text(entity.text)) for entity in found.of(field.name)
            )
        )
        if len(texts) > 1:
            unresolved[field.name] = "conflicting_values"
            continue
        if not texts:
            continue
        text = found.of(field.name)[0].text
        reader = readers.get(field.name)
        value = text if reader is None else await reader(ctx, text)
        if value is None:
            unresolved[field.name] = "unreadable"
        else:
            updates[field.name] = value
    names = [field.name for field in types]
    state = await track_state(ctx, state, updates, known=names)
    filled = {name: value for name, value in state.slots.items() if name not in unresolved}
    clarification = await clarify(ctx, asked_first(required, unresolved), filled, limit=limit)
    ctx.annotate("slots", "complete" if not clarification.needed else "asking")
    return SlotTurn(state, updates, unresolved, clarification)
