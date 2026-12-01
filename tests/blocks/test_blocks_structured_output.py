from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from block_fakes import codes, running, scripted, verified
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from motif.agent.blocks.structured_output import (
    SchemaVerifier,
    StructuredOutputInvalid,
    structured_output,
)
from motif.agent.blocks.structured_output.service import STRUCTURED_PROMPT
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import Verdict


@dataclass(frozen=True)
class Order:
    item: str
    quantity: int


def order_of(response: Mapping[str, Any]) -> Order:
    quantity = response["quantity"]
    if not isinstance(quantity, int) or quantity < 1:
        raise ValueError("quantity must be a positive integer")
    return Order(str(response["item"]), quantity)


async def test_structured_output_parses_the_model_answer() -> None:
    model = scripted({"item": "pen", "quantity": 2})
    async with running(model.provider) as ctx:
        order = await structured_output(
            ctx, model.provider, "two pens", order_of, prompt="extract", parameters={"t": 0}
        )
    assert order == Order("pen", 2)
    assert model.requests == [ModelRequest("extract", "two pens", {"t": 0})]


async def test_structured_output_sends_a_default_instruction_and_no_schema_for_a_function() -> None:
    model = scripted({"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        await structured_output(ctx, model.provider, {"text": "a pen"}, order_of)
    assert model.requests == [ModelRequest(STRUCTURED_PROMPT, {"text": "a pen"}, {})]


@pytest.mark.parametrize(
    "bad",
    [
        {"item": "pen"},
        {"item": "pen", "quantity": 0},
        {"item": "pen", "quantity": "2"},
        ["not", "an", "object"],
    ],
)
async def test_structured_output_retries_rejected_answers(bad: Any) -> None:
    model = scripted(bad, {"item": "pen", "quantity": 3})
    async with running(model.provider) as ctx:
        assert await structured_output(ctx, model.provider, "x", order_of, attempts=2) == Order(
            "pen", 3
        )
    assert model.calls == 2


async def test_structured_output_gives_up_after_the_last_attempt() -> None:
    model = scripted({"item": "pen"}, ["list"], {"quantity": -1})
    async with running(model.provider) as ctx:
        with pytest.raises(StructuredOutputInvalid, match="rejected by the parser") as raised:
            await structured_output(ctx, model.provider, "x", order_of, attempts=3)
    assert model.calls == 3
    assert isinstance(raised.value.__cause__, ValueError)

    invalid = scripted("text")
    async with running(invalid.provider) as ctx:
        with pytest.raises(StructuredOutputInvalid) as raised:
            await structured_output(ctx, invalid.provider, "x", order_of)
    assert isinstance(raised.value.__cause__, ModelResponseInvalid)
    assert invalid.calls == 1


async def test_structured_output_does_not_retry_other_errors() -> None:
    model = scripted(RuntimeError("model down"), {"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        with pytest.raises(RuntimeError, match="model down"):
            await structured_output(ctx, model.provider, "x", order_of, attempts=3)
    assert model.calls == 1


async def test_structured_output_validates_attempts_and_mediation() -> None:
    model = scripted({"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match="attempts: must be at least 1"):
            await structured_output(ctx, model.provider, "x", order_of, attempts=0)
    async with running() as ctx:
        with pytest.raises(MediationDenied):
            await structured_output(ctx, model.provider, "x", order_of)
    assert model.calls == 0


async def test_schema_verifier_passes_parseable_objects() -> None:
    whole = SchemaVerifier("blocks.schema", order_of)
    nested = SchemaVerifier("blocks.schema", order_of, field="order", verifier_id="order-schema")
    assert nested.verifier_id == "order-schema"
    assert (await verified(whole, {"item": "pen", "quantity": 1})).verdict is Verdict.PASS
    passed = await verified(nested, {"order": {"item": "pen", "quantity": 1}})
    assert passed.verdict is Verdict.PASS


@pytest.mark.parametrize(
    "subject",
    [
        {"order": {"item": "pen"}},
        {"order": {"item": "pen", "quantity": 0}},
        {"order": [1, 2]},
        {"order": "pen"},
        {"other": {"item": "pen", "quantity": 1}},
    ],
)
async def test_schema_verifier_fails_unparseable_subjects(subject: Any) -> None:
    result = await verified(SchemaVerifier("blocks.schema", order_of, field="order"), subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == ("schema_mismatch",)
    assert result.diagnostics[0].target == "order"


async def test_schema_verifier_does_not_hide_unexpected_parser_errors() -> None:
    def broken(response: Mapping[str, Any]) -> Any:
        raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):
        await verified(SchemaVerifier("blocks.schema", broken), {"a": 1})
