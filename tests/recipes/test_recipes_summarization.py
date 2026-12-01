import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from block_fakes import running, scripted
from motif.agent.blocks.generate import GenerationInvalid, GroundingVerifier
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.blocks.repository.search import Document
from motif.agent.recipes.summarization import COMBINE_PROMPT, summarize_document
from motif.agent.sdk import Context, ReleaseDecision, ReleaseResult, Runtime, agent


def counting() -> tuple[ModelProvider, list[ModelRequest]]:
    """Summarizes a part as its first word and a combination as the words joined by '+'."""
    seen: list[ModelRequest] = []

    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        seen.append(request)
        if request.instruction == COMBINE_PROMPT:
            return {"text": "+".join(request.input)}
        return {"text": request.input.split()[0]}

    return ModelProvider("writer", complete), seen


async def test_a_short_document_is_one_part_and_one_model_call() -> None:
    model, seen = counting()
    async with running(model) as ctx:
        summary = await summarize_document(ctx, "Alpha beta gamma.", model=model)
    assert summary.text == "Alpha" and summary.rounds == 0 and len(seen) == 1


async def test_parts_are_summarized_in_order_and_combined_in_a_tree() -> None:
    model, seen = counting()
    text = " ".join(f"w{n} " + "x " * 20 for n in range(20))
    async with running(model) as ctx:
        summary = await summarize_document(
            ctx, text, model=model, chunk_size=50, group_size=4, maximum_length=500
        )
    assert summary.parts == tuple(source.text.split()[0] for source in summary.sources)
    remaining, rounds = len(summary.parts), 0
    while remaining > 1:
        remaining, rounds = -(-remaining // 4), rounds + 1
    assert summary.rounds == rounds >= 2
    assert summary.text == "+".join(summary.parts)
    combines = [r for r in seen if r.instruction == COMBINE_PROMPT]
    assert all(len(r.input) <= 4 for r in combines)
    schema = combines[-1].response_schema
    assert schema is not None and schema["properties"]["text"]["maxLength"] == 500


async def test_the_summary_is_released_when_a_judge_finds_it_grounded_in_the_parts() -> None:
    model, _ = counting()
    judge = scripted({"grounded": True}, name="judge")

    @agent(requires=["summary.grounded"])
    async def summarize(ctx: Context) -> ReleaseResult:
        summary = await summarize_document(
            ctx, Document("memo", "Revenue grew 4% in May."), model=model
        )
        return await ctx.release(summary.value, evidence=summary.evidence)

    runtime = Runtime.development(
        providers=[model, judge.provider],
        agents=[summarize],
        verifiers=[GroundingVerifier("summary.grounded", judge.provider, field="text")],
    )
    async with runtime.run("summary") as ctx:
        result = await summarize(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert judge.requests[0].input["evidence"][0][0]["id"] == "memo#1"


async def test_parts_are_summarized_with_bounded_concurrency() -> None:
    in_flight = peak = 0

    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.002)
        in_flight -= 1
        return {"text": "s"}

    model = ModelProvider("writer", complete)
    async with running(model) as ctx:
        await summarize_document(ctx, "word " * 400, model=model, chunk_size=50, concurrency=2)
    assert peak == 2


async def test_a_model_that_keeps_answering_too_long_is_an_error() -> None:
    writer = scripted({"text": "far too long for the limit"}, name="writer")
    async with running(writer.provider) as ctx:
        with pytest.raises(GenerationInvalid, match="longer than 5 characters"):
            await summarize_document(ctx, "short", model=writer.provider, maximum_length=5)
    assert writer.calls == 2


@pytest.mark.parametrize(
    ("source", "options", "message"),
    [
        ("   ", {}, "source: has no text to summarize"),
        ("text", {"group_size": 1}, "group_size: must be at least 2"),
        ("text", {"concurrency": 0}, "concurrency: must be at least 1"),
    ],
)
async def test_inconsistent_arguments_are_refused(
    source: str, options: dict[str, Any], message: str
) -> None:
    writer = scripted({"text": "s"}, name="writer")
    async with running(writer.provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await summarize_document(ctx, source, model=writer.provider, **options)
    assert writer.calls == 0
