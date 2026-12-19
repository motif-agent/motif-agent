from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest

from block_fakes import EventLog, running
from locale_fakes import resolve_day_words
from tystio.agent.blocks import date as dates
from tystio.agent.blocks.clarify import Slot
from tystio.agent.blocks.extract import EntityType
from tystio.agent.blocks.repository.model import ModelProvider, ModelRequest
from tystio.agent.blocks.state import DialogueState
from tystio.agent.recipes.slot_filling import SlotTurn, fill_slots
from tystio.agent.sdk import Context

TODAY = date(2026, 11, 30)
PHONE = EntityType("phone", "mobile number", patterns=(r"01\d-\d{3,4}-\d{4}",))
FIELDS = (EntityType("name", "customer name"), PHONE, EntityType("visit", "visit date"))
REQUIRED = (
    Slot("name", "What is your name?"),
    Slot("phone", "Which number can we call?"),
    Slot("visit", "When would you like to visit?"),
)
NAMES = ("Kim Minsu", "Lee Jiwoo")
DATES = ("tomorrow", "next Friday", "내일", "모레", "the 32nd")


def listening() -> ModelProvider:

    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        message = request.input
        found = [{"type": "name", "text": n} for n in NAMES if n in message]
        found += [{"type": "visit", "text": d} for d in DATES if d in message]
        return {"entities": found}

    return ModelProvider("listener", complete)


async def visit_day(ctx: Context, text: str) -> str | None:
    resolved = await dates.resolve(ctx, text, today=TODAY, rules=resolve_day_words)
    return None if resolved.value is None else resolved.value.isoformat()


async def test_slots_fill_over_turns_and_only_missing_ones_are_asked() -> None:
    model = listening()
    state = DialogueState({})
    turns: list[SlotTurn] = []
    async with running(model) as ctx:
        for message in ["Hi, this is Kim Minsu", "call 010-1234-5678, visit 내일"]:
            turn = await fill_slots(
                ctx,
                message,
                state,
                fields=FIELDS,
                required=REQUIRED,
                model=model,
                readers={"visit": visit_day},
            )
            state = turn.state
            turns.append(turn)
    assert [turn.questions for turn in turns] == [("Which number can we call?",), ()]
    turn = turns[-1]
    assert turn.complete
    assert dict(turn.slots) == {
        "name": "Kim Minsu",
        "phone": "010-1234-5678",
        "visit": "2026-12-01",
    }
    assert turn.updated == {"phone": "010-1234-5678", "visit": "2026-12-01"}
    assert state.turn == 2


async def test_two_different_values_in_one_message_are_asked_back_first() -> None:
    model = listening()
    state = DialogueState({"visit": "2026-12-01"})
    log = EventLog()
    async with running(model, log=log) as ctx:
        turn = await fill_slots(
            ctx,
            "Kim Minsu, maybe 내일 or 모레",
            state,
            fields=FIELDS,
            required=REQUIRED,
            model=model,
        )
    assert turn.unresolved == {"visit": "conflicting_values"}
    assert turn.slots["visit"] == "2026-12-01"
    assert turn.questions == ("When would you like to visit?",)
    assert turn.clarification.missing == ("visit", "phone")
    assert {"role": "slot_filling", "slots": "asking"} in log.block_annotations()


async def test_a_value_the_reader_cannot_read_is_unresolved_and_asked() -> None:
    model = listening()
    async with running(model) as ctx:
        turn = await fill_slots(
            ctx,
            "Kim Minsu, 010-1111-2222, the 32nd",
            DialogueState({}),
            fields=FIELDS,
            required=REQUIRED,
            model=model,
            readers={"visit": visit_day},
        )
    assert turn.unresolved == {"visit": "unreadable"}
    assert "visit" not in turn.slots
    assert turn.questions == ("When would you like to visit?",)


async def test_a_correction_replaces_the_earlier_value() -> None:
    model = listening()
    state = DialogueState({"name": "Kim Minsu", "phone": "010-1234-5678", "visit": "2026-12-01"})
    async with running(model) as ctx:
        turn = await fill_slots(
            ctx,
            "sorry, make it 모레",
            state,
            fields=FIELDS,
            required=REQUIRED,
            model=model,
            readers={"visit": visit_day},
        )
    assert turn.slots["visit"] == "2026-12-02" and turn.complete


async def test_patterns_alone_fill_slots_without_a_model() -> None:
    async with running() as ctx:
        turn = await fill_slots(
            ctx,
            "010-9876-5432",
            DialogueState({}),
            fields=[PHONE],
            required=[Slot("phone", "Number?")],
        )
    assert turn.complete and turn.slots == {"phone": "010-9876-5432"}


async def test_the_limit_controls_how_many_questions_one_turn_asks() -> None:
    model = listening()
    async with running(model) as ctx:
        turn = await fill_slots(
            ctx, "hello", DialogueState({}), fields=FIELDS, required=REQUIRED, model=model, limit=2
        )
    assert turn.questions == ("What is your name?", "Which number can we call?")


async def noop(ctx: Context, text: str) -> str:
    return text


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"fields": []}, "fields: give at least one field and unique names"),
        ({"fields": ["Name", "name "]}, "fields: give at least one field and unique names"),
        ({"required": [Slot("email", "Email?")]}, "required: every slot must name"),
        ({"required": Slot("name", "Name?")}, "required: every slot must name"),
        ({"readers": {"email": noop}}, "readers: name a slot that is not one of the fields"),
        ({"readers": {"name": "upper"}}, "readers: every reader must be an async function"),
        ({"fields": ["name"], "required": []}, "model: give a model, or patterns"),
        ({"limit": 0}, "limit: must be at least 1"),
    ],
)
async def test_inconsistent_arguments_are_refused_before_any_work(
    options: dict[str, Any], message: str
) -> None:
    arguments: dict[str, Any] = {"fields": FIELDS, "required": REQUIRED, **options}
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await fill_slots(ctx, "hello", DialogueState({}), **arguments)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ("name", r"recipes/slot_filling.py: fields: must be a sequence of fields, not one string"),
        ([42], r"recipes/slot_filling.py: fields: every field must be an EntityType or a name"),
    ],
)
async def test_field_errors_name_the_recipe(fields: Any, message: str) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await fill_slots(ctx, "hello", DialogueState({}), fields=fields, required=[])
