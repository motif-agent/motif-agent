import math
from typing import Any

import pytest

from block_fakes import running
from tystio.agent.blocks import state as states
from tystio.agent.blocks.state import DialogueState
from tystio.agent.blocks.state.service import next_state


def test_dialogue_state_owns_a_json_copy_of_its_slots() -> None:
    source: dict[str, Any] = {"city": "Seoul", "dates": ["2026-01-01"]}
    state = DialogueState(source, 2)
    source["dates"].append("2026-01-02")
    source["city"] = "Busan"
    assert dict(state.slots) == {"city": "Seoul", "dates": ["2026-01-01"]}
    with pytest.raises(TypeError):
        state.slots["city"] = "x"  # type: ignore[index]


def test_dialogue_state_round_trips_through_a_dict() -> None:
    state = DialogueState({"n": 1, "nested": {"a": [1, 2]}}, 3)
    data = state.to_dict()
    assert data == {"slots": {"n": 1, "nested": {"a": [1, 2]}}, "turn": 3}
    data["slots"]["nested"]["a"].append(3)
    assert state.slots["nested"] == {"a": [1, 2]}
    assert DialogueState.from_dict(state.to_dict()) == state


@pytest.mark.parametrize(
    "data",
    [None, [], {"slots": {}}, {"slots": {}, "turn": 0, "extra": 1}, {"turn": 0}],
)
def test_from_dict_refuses_other_shapes(data: Any) -> None:
    with pytest.raises(ValueError, match="must be an object with slots and turn"):
        DialogueState.from_dict(data)


@pytest.mark.parametrize(
    ("slots", "turn", "message"),
    [
        ([("a", 1)], 0, "slots: must be a mapping"),
        ({1: "a"}, 0, "names must be strings"),
        ({"a": {1, 2}}, 0, "'a' is not a JSON value"),
        ({"a": math.nan}, 0, "'a' is not a JSON value"),
        ({"a": (1, 2)}, 0, "'a' is not a JSON value"),
        ({"a": {1: "x"}}, 0, "'a' is not a JSON value"),
        ({}, -1, "turn: must be a non-negative integer"),
        ({}, True, "turn: must be a non-negative integer"),
        ({}, 1.0, "turn: must be a non-negative integer"),
    ],
)
def test_dialogue_state_refuses_invalid_slots_and_turns(
    slots: Any, turn: Any, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        DialogueState(slots, turn)


def test_next_state_merges_mentions_keeps_the_rest_and_counts_the_turn() -> None:
    state = DialogueState({"city": "Seoul", "date": "today", "people": 2}, 4)
    updated = next_state(state, {"city": "Busan", "date": "  ", "people": None, "budget": 0})
    assert dict(updated.slots) == {"city": "Busan", "date": "today", "people": 2, "budget": 0}
    assert updated.turn == 5
    assert dict(state.slots) == {"city": "Seoul", "date": "today", "people": 2}


def test_next_state_clears_named_slots() -> None:
    state = DialogueState({"city": "Seoul", "date": "today"})
    cleared = next_state(state, {"people": 3}, clear=["date", "missing"])
    assert dict(cleared.slots) == {"city": "Seoul", "people": 3}
    assert cleared.turn == 1


def test_next_state_checks_known_slot_names() -> None:
    state = DialogueState({})
    known = ["city", "date"]
    assert dict(next_state(state, {"city": "x"}, known=known).slots) == {"city": "x"}
    with pytest.raises(ValueError, match="updates: unknown slots color, size"):
        next_state(state, {"color": "red", "city": "x", "size": 1}, known=known)
    with pytest.raises(ValueError, match="clear: unknown slots color"):
        next_state(state, {}, known=known, clear=["color"])


def test_next_state_refuses_updating_and_clearing_the_same_slot() -> None:
    with pytest.raises(ValueError, match="both updated and cleared"):
        next_state(DialogueState({"a": 1}), {"a": 2}, clear=["a"])


def test_next_state_refuses_a_non_json_update() -> None:
    with pytest.raises(ValueError, match="'a' is not a JSON value"):
        next_state(DialogueState({}), {"a": object()})


async def test_state_track_block_advances_the_conversation() -> None:
    async with running() as ctx:
        first = await states.track(ctx, DialogueState({}), {"city": "Seoul"}, known=["city", "day"])
        second = await states.track(ctx, first, {"day": "mon"}, clear=["city"])
    assert (dict(first.slots), first.turn) == ({"city": "Seoul"}, 1)
    assert (dict(second.slots), second.turn) == ({"day": "mon"}, 2)
