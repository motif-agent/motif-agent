import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Self

from tystio.agent.blocks.common import is_empty, string_tuple
from tystio.agent.kernel.digest import json_copy

MODULE = "blocks/state/service.py"

STATE_FIELDS = frozenset({"slots", "turn"})


def slot_copy(name: str, value: Any) -> Any:
    try:
        copied = json_copy(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{MODULE}: slots: '{name}' is not a JSON value") from error
    if copied != value:
        raise ValueError(f"{MODULE}: slots: '{name}' is not a JSON value")
    return copied


@dataclass(frozen=True)
class DialogueState:
    slots: Mapping[str, Any]
    turn: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.slots, Mapping):
            raise ValueError(f"{MODULE}: slots: must be a mapping")
        owned: dict[str, Any] = {}
        for name, value in self.slots.items():
            if not isinstance(name, str):
                raise ValueError(f"{MODULE}: slots: names must be strings")
            owned[name] = slot_copy(name, value)
        object.__setattr__(self, "slots", MappingProxyType(owned))
        if isinstance(self.turn, bool) or not isinstance(self.turn, int) or self.turn < 0:
            raise ValueError(f"{MODULE}: turn: must be a non-negative integer")

    def to_dict(self) -> dict[str, Any]:
        return {"slots": copy.deepcopy(dict(self.slots)), "turn": self.turn}

    @classmethod
    def from_dict(cls, data: Any) -> Self:
        if not isinstance(data, Mapping) or set(data) != STATE_FIELDS:
            raise ValueError(f"{MODULE}: data: must be an object with slots and turn")
        return cls(data["slots"], data["turn"])


def require_known(names: Sequence[str], known: Sequence[str] | None, target: str) -> None:
    unknown = [] if known is None else [name for name in names if name not in known]
    if unknown:
        raise ValueError(f"{MODULE}: {target}: unknown slots {', '.join(unknown)}")


def next_state(
    state: DialogueState,
    updates: Mapping[str, Any],
    *,
    known: Sequence[str] | None = None,
    clear: Sequence[str] = (),
) -> DialogueState:
    if known is not None:
        known = string_tuple(MODULE, "known", known)
    clear = string_tuple(MODULE, "clear", clear)
    require_known(list(updates), known, "updates")
    require_known(clear, known, "clear")
    if set(clear) & set(updates):
        raise ValueError(f"{MODULE}: clear: a slot cannot be both updated and cleared")
    mentioned = {name: value for name, value in updates.items() if not is_empty(value)}
    carried = {name: value for name, value in state.slots.items() if name not in clear}
    return DialogueState({**carried, **mentioned}, state.turn + 1)
