from collections.abc import Mapping
from typing import Any

import pytest

from block_fakes import EventLog, running, scripted
from domain_blocks import keyword_search
from motif.agent.blocks.answer import AnswerInvalid
from motif.agent.blocks.generate import CitationVerifier, GroundingVerifier
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.blocks.repository.search import Document, SearchProvider
from motif.agent.recipes.grounded_rag import answer_from_documents, answer_from_sources
from motif.agent.recipes.hybrid_search import SourceFailure, hybrid_search
from motif.agent.sdk import Context, ReleaseDecision, ReleaseResult, Runtime, agent
from recipe_fakes import FAQ, failing_source, quoting_model

CITED = "answer.cited"


async def test_level_one_answer_is_released_with_its_citations_checked() -> None:
    index = keyword_search("index", FAQ)
    writer = quoting_model()

    @agent(requires=[CITED])
    async def ask(ctx: Context, question: str) -> ReleaseResult:
        found = await answer_from_sources(ctx, question, [index], model=writer)
        return await ctx.release(found.value, evidence=found.evidence)

    runtime = Runtime.development(
        providers=[index, writer], agents=[ask], verifiers=[CitationVerifier(CITED)]
    )
    async with runtime.run("rag") as ctx:
        result = await ask(ctx, "Can unused items be refunded?")
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value["text"] == "Unused items can be refunded within 14 days of delivery"


async def test_a_quote_that_is_not_in_the_context_is_blocked_at_release() -> None:
    writer = quoting_model()
    documents = (FAQ[0],)

    @agent(requires=[CITED])
    async def ask(ctx: Context) -> ReleaseResult:
        found = await answer_from_documents(ctx, "refund?", documents, model=writer)
        forged = {
            **found.value,
            "claims": [
                {
                    "text": "x",
                    "citations": [{"evidence_id": "refund", "quote": "refunded within 90 days"}],
                }
            ],
        }
        return await ctx.release(forged, evidence=found.evidence)

    runtime = Runtime.development(
        providers=[writer], agents=[ask], verifiers=[CitationVerifier(CITED)]
    )
    async with runtime.run("forged") as ctx:
        result = await ask(ctx)
    assert result.decision is ReleaseDecision.BLOCK
    assert [d.code for d in result.diagnostics] == ["quote_mismatch"]


async def test_no_search_result_abstains_without_asking_the_model() -> None:
    index = keyword_search("index", FAQ)
    writer = scripted({"text": "made up", "claims": []}, name="writer")
    async with running(index, writer.provider) as ctx:
        found = await answer_from_sources(ctx, "gift cards?", [index], model=writer.provider)
    assert found.abstained and found.text is None and found.documents == ()
    assert writer.calls == 0


async def test_an_invalid_citation_is_retried_once_by_default() -> None:
    bad = {
        "text": "14 days",
        "claims": [
            {
                "text": "14",
                "citations": [{"evidence_id": "refund", "quote": "within 90 days of delivery"}],
            }
        ],
    }
    good = {
        "text": "14 days",
        "claims": [
            {
                "text": "14",
                "citations": [{"evidence_id": "refund", "quote": "within 14 days of delivery"}],
            }
        ],
    }
    writer = scripted(bad, good, name="writer")
    async with running(writer.provider) as ctx:
        found = await answer_from_documents(ctx, "refund?", FAQ, model=writer.provider)
    assert writer.calls == 2
    assert [document.id for document in found.cited] == ["refund"]


async def test_an_answer_that_keeps_misquoting_is_an_error_not_an_answer() -> None:
    bad = {
        "text": "x",
        "claims": [
            {
                "text": "x",
                "citations": [{"evidence_id": "refund", "quote": "never said anything like this"}],
            }
        ],
    }
    writer = scripted(bad, name="writer")
    async with running(writer.provider) as ctx:
        with pytest.raises(AnswerInvalid, match="quote_mismatch"):
            await answer_from_documents(ctx, "refund?", FAQ, model=writer.provider)
    assert writer.calls == 2


async def test_the_budget_limits_what_the_model_sees_and_reports_what_was_dropped() -> None:
    writer = quoting_model()
    async with running(writer) as ctx:
        found = await answer_from_documents(ctx, "policy?", FAQ, model=writer, budget=120)
    assert sum(len(document.text) for document in found.documents) <= 120
    assert [dropped.id for dropped in found.dropped] == ["exchange"]
    assert found.evidence == (
        [{"id": d.id, "text": d.text, "score": None, "metadata": {}} for d in found.documents],
    )


async def test_a_partial_search_is_visible_on_the_answer() -> None:
    index = keyword_search("index", FAQ)
    broken = failing_source("broken", ConnectionError("down"))
    writer = quoting_model()
    log = EventLog()
    async with running(index, broken, writer, log=log) as ctx:
        found = await answer_from_sources(ctx, "refunded?", [broken, index], model=writer)
    assert found.failures == (SourceFailure("broken", "ConnectionError"),)
    assert not found.abstained
    assert {"role": "grounded_rag", "search": "partial"} in log.block_annotations()


async def test_level_two_reuses_the_search_and_adds_its_own_filter() -> None:
    index = keyword_search("index", FAQ)
    writer = quoting_model()
    async with running(index, writer) as ctx:
        found = await hybrid_search(ctx, "once of delivery", [index], limit=3)
        recent = [document for document in found.documents if document.id != "refund"]
        grounded = await answer_from_documents(ctx, "exchange?", recent, model=writer)
    assert {document.id for document in grounded.documents} == {"exchange"}


async def test_a_grounding_judge_can_be_added_without_changing_the_recipe() -> None:
    writer = quoting_model()
    asked: list[Any] = []

    async def judge(request: ModelRequest) -> Mapping[str, Any]:
        asked.append(request.input)
        return {"grounded": True}

    judge_model = ModelProvider("judge", judge)

    @agent(requires=[CITED, "answer.grounded"])
    async def ask(ctx: Context) -> ReleaseResult:
        found = await answer_from_documents(ctx, "refund?", FAQ, model=writer)
        return await ctx.release(found.value, evidence=found.evidence)

    runtime = Runtime.development(
        providers=[writer, judge_model],
        agents=[ask],
        verifiers=[
            CitationVerifier(CITED),
            GroundingVerifier("answer.grounded", judge_model, field="text"),
        ],
    )
    async with runtime.run("judged") as ctx:
        result = await ask(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert len(asked) == 1 and asked[0]["subject"] == result.value["text"]


async def test_empty_documents_abstain_and_an_abstention_fails_the_citation_check() -> None:
    writer = scripted({"text": None, "claims": []}, name="writer")

    @agent(requires=[CITED])
    async def ask(ctx: Context) -> ReleaseResult:
        found = await answer_from_documents(ctx, "?", [Document("a", "")], model=writer.provider)
        return await ctx.release(found.value, evidence=found.evidence)

    runtime = Runtime.development(
        providers=[writer.provider], agents=[ask], verifiers=[CitationVerifier(CITED)]
    )
    async with runtime.run("abstain") as ctx:
        result = await ask(ctx)
    assert result.decision is ReleaseDecision.BLOCK
    assert [d.code for d in result.diagnostics] == ["claims_missing"]


@pytest.mark.parametrize(
    ("options", "message"),
    [({"budget": 0}, "budget: must be a positive integer"), ({"attempts": 0}, "attempts")],
)
async def test_bad_arguments_are_refused_before_any_source_is_searched(
    options: dict[str, Any], message: str
) -> None:
    searched: list[str] = []

    async def search(request: Any) -> list[Document]:
        searched.append(request.query)
        return list(FAQ)

    index = SearchProvider("index", search)
    writer = quoting_model()
    async with running(index, writer) as ctx:
        with pytest.raises(ValueError, match=message):
            await answer_from_sources(ctx, "refund?", [index], model=writer, **options)
    assert searched == []
