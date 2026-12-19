from typing import Any

import pytest

from block_fakes import EventLog, plain, running, scripted
from tystio.agent.blocks import json_value
from tystio.agent.blocks.answer import Answer, AnswerInvalid, Citation, Claim, answer
from tystio.agent.blocks.generate import CitationVerifier
from tystio.agent.blocks.repository.model import ModelRequest
from tystio.agent.blocks.repository.search import Document
from tystio.agent.sdk import ReleaseDecision, Runtime, Verdict, agent

DOCUMENTS = (
    Document("faq-1", "환불은 결제 후 7일 이내에 가능합니다.", 0.9, {"page": 2}),
    Document("faq-2", "교환은 고객센터로 문의하세요.", 0.7),
)
GOOD = {
    "text": "결제 후 7일 이내라면 환불됩니다.",
    "claims": [
        {
            "text": "7일 이내 환불",
            "citations": [{"evidence_id": "faq-1", "quote": "결제 후 7일 이내에 가능"}],
        }
    ],
}


async def test_answer_returns_claims_whose_quotes_are_in_the_cited_documents() -> None:
    model = scripted(GOOD)
    log = EventLog()
    async with running(model.provider, log=log) as ctx:
        result = await answer(ctx, "환불 되나요?", DOCUMENTS, model=model.provider)
    assert result == Answer(
        "결제 후 7일 이내라면 환불됩니다.",
        (Claim("7일 이내 환불", (Citation("faq-1", "결제 후 7일 이내에 가능"),)),),
    )
    assert result.cited_ids == ("faq-1",) and not result.abstained
    request = model.requests[0]
    assert request.input == {
        "question": "환불 되나요?",
        "documents": [
            {"id": "faq-1", "text": "환불은 결제 후 7일 이내에 가능합니다."},
            {"id": "faq-2", "text": "교환은 고객센터로 문의하세요."},
        ],
    }
    assert request.parameters == {"task": "answer"}
    assert log.block_annotations() == [{"role": "answer", "outcome": "answered"}]


def cited(evidence_id: str, quote: str) -> dict[str, Any]:
    return {
        "text": "t",
        "claims": [{"text": "c", "citations": [{"evidence_id": evidence_id, "quote": quote}]}],
    }


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ({"claims": []}, "response has no 'text' field"),
        ({"text": "", "claims": GOOD["claims"]}, "text: must be a non-empty string"),
        ({"text": "t", "claims": []}, "back its text with at least one claim"),
        ({"text": "t", "claims": "x"}, "'claims' must be a list"),
        ({"text": None, "claims": GOOD["claims"]}, "abstained answer must not make claims"),
        ({"text": "t", "claims": ["c"]}, "each claim must be an object"),
        ({"text": "t", "claims": [{"text": "c", "citations": []}]}, "cite at least one"),
        ({"text": "t", "claims": [{"text": "c", "citations": ["faq-1"]}]}, "must be an object"),
        (cited("faq-9", "결제 후 7일 이내에 가능"), "evidence_not_found for evidence 'faq-9'"),
        (cited("faq-1", "7일"), "quote_too_short"),
        (cited("faq-2", "결제 후 7일 이내에 가능"), "quote_mismatch for evidence 'faq-2'"),
        ({"text": "t", "claims": [{"text": "c", "citations": [{"evidence_id": 1}]}]}, "string"),
    ],
)
async def test_answer_retries_then_refuses_an_unbacked_answer(bad: Any, message: str) -> None:
    retried = scripted(bad, GOOD)
    refused = scripted(bad, name="refusing")
    async with running(retried.provider, refused.provider) as ctx:
        assert (
            await answer(ctx, "q", DOCUMENTS, model=retried.provider, attempts=2)
        ).text is not None
        with pytest.raises(AnswerInvalid, match=message):
            await answer(ctx, "q", DOCUMENTS, model=refused.provider, attempts=2)
    assert retried.calls == 2 and refused.calls == 2


async def test_answer_abstains_without_asking_when_there_is_nothing_to_cite() -> None:
    model = scripted(GOOD)
    log = EventLog()
    async with running(model.provider, log=log) as ctx:
        result = await answer(ctx, "환불 되나요?", (), model=model.provider)
    assert result == Answer(None, ()) and result.abstained
    assert model.calls == 0
    assert log.block_annotations() == [{"role": "answer", "outcome": "abstained"}]


async def test_answer_passes_on_the_model_abstention() -> None:
    model = scripted({"text": None})
    async with running(model.provider) as ctx:
        result = await answer(
            ctx,
            "q",
            DOCUMENTS,
            model=model.provider,
            prompt="p",
            parameters={"temperature": 0, "task": "x"},
        )
    assert result.abstained
    assert plain(model.requests)[0] == ModelRequest(
        "p", model.requests[0].input, {"temperature": 0, "task": "answer"}
    )


@pytest.mark.parametrize(
    ("question", "documents", "message"),
    [
        (" ", DOCUMENTS, "question: must be a non-empty string"),
        ("q", (DOCUMENTS[0], DOCUMENTS[0]), "identifiers must be unique"),
        ("q", ({"id": "a", "text": "x"},), "every item must be a Document"),
    ],
)
async def test_answer_refuses_inconsistent_arguments(
    question: str, documents: Any, message: str
) -> None:
    model = scripted(GOOD)
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await answer(ctx, question, documents, model=model.provider)
        with pytest.raises(ValueError, match="attempts: must be at least 1"):
            await answer(ctx, "q", DOCUMENTS, model=model.provider, attempts=0)
    assert model.calls == 0


@pytest.mark.parametrize(
    ("response", "decision"),
    [(GOOD, ReleaseDecision.RELEASE), ({"text": None}, ReleaseDecision.BLOCK)],
)
async def test_a_cited_answer_is_released_through_the_citation_verifier(
    response: Any, decision: ReleaseDecision
) -> None:
    model = scripted(response)
    verdicts: list[Verdict] = []

    @agent(requires=["answer.cited"])
    async def support(ctx: Any) -> Any:
        found = await answer(ctx, "환불 되나요?", DOCUMENTS, model=model.provider)
        released = json_value(found)
        verdicts.append(await ctx.verify("answer.cited", released, [json_value(DOCUMENTS)]))
        return await ctx.release(released)

    runtime = Runtime.development(
        providers=[model.provider], agents=[support], verifiers=[CitationVerifier("answer.cited")]
    )
    async with runtime.run("answer-release") as ctx:
        result = await support(ctx)
    assert result.decision is decision
    assert verdicts == [Verdict.PASS if decision is ReleaseDecision.RELEASE else Verdict.FAIL]
