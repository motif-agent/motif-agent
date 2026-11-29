import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Self

from motif.agent.blocks.common import is_empty

STATE_FIELDS = frozenset({"slots", "turn"})


def json_copy_or_none(value: Any) -> tuple[Any] | None:
    try:
        copied = json.loads(json.dumps(value, allow_nan=False))
    except (TypeError, ValueError):
        return None
    return (copied,) if copied == value else None


@dataclass(frozen=True)
class DialogueState:
    slots: Mapping[str, Any]
    turn: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.slots, Mapping):
            raise ValueError("blocks/track_state/service.py: slots: must be a mapping")
        owned: dict[str, Any] = {}
        for name, value in self.slots.items():
            if not isinstance(name, str):
                raise ValueError("blocks/track_state/service.py: slots: names must be strings")
            copied = json_copy_or_none(value)
            if copied is None:
                raise ValueError(
                    f"blocks/track_state/service.py: slots: '{name}' is not a JSON value"
                )
            owned[name] = copied[0]
        object.__setattr__(self, "slots", MappingProxyType(owned))
        if isinstance(self.turn, bool) or not isinstance(self.turn, int) or self.turn < 0:
            raise ValueError("blocks/track_state/service.py: turn: must be a non-negative integer")

    def to_dict(self) -> dict[str, Any]:
        return {"slots": copy.deepcopy(dict(self.slots)), "turn": self.turn}

    @classmethod
    def from_dict(cls, data: Any) -> Self:
        if not isinstance(data, Mapping) or set(data) != STATE_FIELDS:
            raise ValueError(
                "blocks/track_state/service.py: data: must be an object with slots and turn"
            )
        return cls(data["slots"], data["turn"])


def require_known(names: Sequence[str], known: Sequence[str] | None, target: str) -> None:
    unknown = [] if known is None else [name for name in names if name not in known]
    if unknown:
        raise ValueError(
            f"blocks/track_state/service.py: {target}: unknown slots {', '.join(unknown)}"
        )


def next_state(
    state: DialogueState,
    updates: Mapping[str, Any],
    *,
    known: Sequence[str] | None = None,
    clear: Sequence[str] = (),
) -> DialogueState:
    require_known(list(updates), known, "updates")
    require_known(clear, known, "clear")
    if set(clear) & set(updates):
        raise ValueError(
            "blocks/track_state/service.py: clear: a slot cannot be both updated and cleared"
        )
    mentioned = {name: value for name, value in updates.items() if not is_empty(value)}
    carried = {name: value for name, value in state.slots.items() if name not in clear}
    return DialogueState({**carried, **mentioned}, state.turn + 1)
