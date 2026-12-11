from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from block_fakes import codes, running, scripted, verified
from motif.agent.blocks import output
from motif.agent.blocks.output import (
    SchemaVerifier,
    StructuredOutputInvalid,
)
from motif.agent.blocks.output.service import STRUCTURED_PROMPT
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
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


async def test_output_generate_parses_the_model_answer() -> None:
    model = scripted({"item": "pen", "quantity": 2})
    async with running(model.provider) as ctx:
        order = await output.generate(
            ctx, "two pens", order_of, model=model.provider, prompt="extract", parameters={"t": 0}
        )
    assert order == Order("pen", 2)
    assert model.requests == [ModelRequest("extract", "two pens", {"t": 0})]


async def test_output_generate_sends_a_default_instruction_and_no_schema_for_a_function() -> None:
    model = scripted({"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        await output.generate(ctx, {"text": "a pen"}, order_of, model=model.provider)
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
async def test_output_generate_retries_rejected_answers(bad: Any) -> None:
    model = scripted(bad, {"item": "pen", "quantity": 3})
    async with running(model.provider) as ctx:
        assert await output.generate(ctx, "x", order_of, model=model.provider, attempts=2) == Order(
            "pen", 3
        )
    assert model.calls == 2


async def test_output_generate_gives_up_after_the_last_attempt() -> None:
    model = scripted({"item": "pen"}, ["list"], {"quantity": -1})
    async with running(model.provider) as ctx:
        with pytest.raises(StructuredOutputInvalid, match="rejected by the parser") as raised:
            await output.generate(ctx, "x", order_of, model=model.provider, attempts=3)
    assert model.calls == 3
    assert isinstance(raised.value.__cause__, ValueError)

    invalid = scripted("text")
    async with running(invalid.provider) as ctx:
        with pytest.raises(StructuredOutputInvalid) as raised:
            await output.generate(ctx, "x", order_of, model=invalid.provider)
    assert isinstance(raised.value.__cause__, ModelResponseInvalid)
    assert invalid.calls == 1


async def test_output_generate_does_not_retry_other_errors() -> None:
    model = scripted(RuntimeError("model down"), {"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        with pytest.raises(RuntimeError, match="model down"):
            await output.generate(ctx, "x", order_of, model=model.provider, attempts=3)
    assert model.calls == 1


@pytest.mark.parametrize(
    "error", [KeyError("api_key missing"), ValueError("bad region"), TypeError("bad client")]
)
async def test_output_generate_raises_a_provider_error_unchanged_on_the_first_attempt(
    error: Exception,
) -> None:
    model = scripted(error, {"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        with pytest.raises(type(error)) as raised:
            await output.generate(ctx, "x", order_of, model=model.provider, attempts=3)
    assert raised.value is error
    assert model.calls == 1


async def test_output_generate_validates_attempts_and_mediation() -> None:
    model = scripted({"item": "pen", "quantity": 1})
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match="attempts: must be at least 1"):
            await output.generate(ctx, "x", order_of, model=model.provider, attempts=0)
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await output.generate(ctx, "x", order_of, model=model.provider)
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
