import pytest

from block_fakes import running
from tystio.agent.blocks.clarify import Clarification, Slot, clarify

SLOTS = (
    Slot("city", "Which city?"),
    Slot("date", "Which date?"),
    Slot("people", "How many people?"),
)


async def test_clarify_asks_for_the_first_missing_slot() -> None:
    async with running() as ctx:
        asked = await clarify(ctx, SLOTS, {"city": "Seoul", "date": " ", "people": None})
    assert asked == Clarification(("date", "people"), ("Which date?",))
    assert asked.needed


async def test_clarify_asks_up_to_the_limit_in_slot_order() -> None:
    async with running() as ctx:
        asked = await clarify(ctx, SLOTS, {}, limit=2)
        everything = await clarify(ctx, SLOTS, {}, limit=10)
    assert asked.missing == ("city", "date", "people")
    assert asked.questions == ("Which city?", "Which date?")
    assert everything.questions == tuple(slot.question for slot in SLOTS)


async def test_clarify_needs_nothing_when_every_slot_is_filled() -> None:
    async with running() as ctx:
        done = await clarify(ctx, SLOTS, {"city": "Seoul", "date": "mon", "people": 0})
    assert done == Clarification((), ())
    assert not done.needed


@pytest.mark.parametrize(
    ("required", "limit", "message"),
    [
        ((Slot("a", "A?"), Slot("a", "Again?")), 1, "slot names must be unique"),
        ((Slot("a", "  "),), 1, "every slot needs a question"),
        ((Slot("a", "A?"),), 0, "limit: must be at least 1"),
    ],
)
async def test_clarify_refuses_inconsistent_arguments(
    required: tuple[Slot, ...], limit: int, message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await clarify(ctx, required, {}, limit=limit)
