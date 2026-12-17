from typing import Any

import pytest

from block_fakes import FakeCalls, codes, plain, plain_asked, running, scripted, verified
from motif.agent.blocks.generate import (
    GROUNDING_PROMPT,
    CitationVerifier,
    GenerationInvalid,
    GroundingVerifier,
    generate,
)
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import MODEL_ACTION, ReleaseDecision, Verdict, agent

DOCUMENTS = {
    "d1": "The quarterly revenue grew by 12 percent in Seoul.",
    "d2": "Costs stayed flat across every region.",
}


async def test_generate_returns_the_model_text() -> None:
    model = scripted({"text": "A short summary."})
    async with running(model.provider) as ctx:
        text = await generate(
            ctx, "summarize", {"doc": "long"}, model=model.provider, parameters={"temperature": 0}
        )
    assert text == "A short summary."
    assert plain(model.requests) == [ModelRequest("summarize", {"doc": "long"}, {"temperature": 0})]


@pytest.mark.parametrize(
    "bad",
    [{}, {"text": ""}, {"text": "   "}, {"text": 42}, {"answer": "x"}, ["text"], "text"],
)
async def test_generate_retries_an_invalid_answer(bad: Any) -> None:
    model = scripted(bad, {"text": "fine"})
    async with running(model.provider) as ctx:
        assert await generate(ctx, "p", "x", model=model.provider, attempts=2) == "fine"
    assert model.calls == 2


async def test_generate_enforces_the_maximum_length() -> None:
    model = scripted({"text": "x" * 11}, {"text": "x" * 10})
    async with running(model.provider) as ctx:
        assert await generate(
            ctx, "p", "x", model=model.provider, maximum_length=10, attempts=2
        ) == ("x" * 10)
    single = scripted({"text": "too long"})
    async with running(single.provider) as ctx:
        with pytest.raises(GenerationInvalid, match="longer than 3 characters"):
            await generate(ctx, "p", "x", model=single.provider, maximum_length=3)


async def test_generate_raises_once_attempts_are_exhausted() -> None:
    model = scripted({"text": ""})
    async with running(model.provider) as ctx:
        with pytest.raises(GenerationInvalid, match="text: must be a non-empty string"):
            await generate(ctx, "p", "x", model=model.provider, attempts=3)
    assert model.calls == 3
    listed = scripted(["no"])
    async with running(listed.provider) as ctx:
        with pytest.raises(ModelResponseInvalid, match="must be a JSON object"):
            await generate(ctx, "p", "x", model=listed.provider)


async def test_generate_validates_arguments_and_mediation() -> None:
    model = scripted({"text": "x"})
    async with running(model.provider) as ctx:
        bad: tuple[Any, ...] = (0, True, 2.0, "5")
        for maximum_length in bad:
            with pytest.raises(ValueError, match="maximum_length: must be at least 1"):
                await generate(ctx, "p", "x", model=model.provider, maximum_length=maximum_length)
        with pytest.raises(ValueError, match="attempts: must be at least 1"):
            await generate(ctx, "p", "x", model=model.provider, attempts=0)
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await generate(ctx, "p", "x", model=model.provider)
    assert model.calls == 0


def cited(*citations: Any) -> dict[str, Any]:
    return {"claims": [{"text": "claim", "citations": list(citations)}]}


async def test_citation_verifier_passes_every_backed_claim() -> None:
    subject = {
        "claims": [
            {"citations": [{"evidence_id": "d1", "quote": "revenue grew by 12 percent"}]},
            {
                "citations": [
                    {"evidence_id": "d2", "quote": "Costs stayed flat"},
                    {"evidence_id": "d1", "quote": "in Seoul."},
                ]
            },
        ]
    }
    result = await verified(CitationVerifier("blocks.citation", DOCUMENTS), subject)
    assert result.verdict is Verdict.PASS
    assert result.diagnostics == ()


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ({"claims": []}, ("claims_missing",)),
        ({"claims": "x"}, ("claims_missing",)),
        ({}, ("claims_missing",)),
        ({"claims": [{"text": "c"}]}, ("citation_missing",)),
        ({"claims": [{"text": "c", "citations": []}]}, ("citation_missing",)),
        ({"claims": ["c"]}, ("citation_missing",)),
        (cited({"evidence_id": "d9", "quote": "revenue grew"}), ("evidence_not_found",)),
        (cited("d1"), ("evidence_not_found",)),
        (cited({"evidence_id": "d1", "quote": "grew"}), ("quote_too_short",)),
        (cited({"evidence_id": "d1", "quote": "revenue fell"}), ("quote_mismatch",)),
        (
            cited(
                {"evidence_id": "d1", "quote": "revenue grew"},
                {"evidence_id": "d2", "quote": "Costs rose sharply"},
                {"evidence_id": "d3", "quote": "anything at all"},
            ),
            ("quote_mismatch", "evidence_not_found"),
        ),
    ],
)
async def test_citation_verifier_fails_unbacked_claims(
    subject: Any, expected: tuple[str, ...]
) -> None:
    result = await verified(CitationVerifier("blocks.citation", DOCUMENTS), subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == expected


async def test_citation_verifier_names_the_claim_and_evidence() -> None:
    subject = {"answer": {"claims": [{"citations": []}, cited({"evidence_id": "d9"})["claims"][0]]}}
    verifier = CitationVerifier("blocks.citation", DOCUMENTS, field="answer.claims")
    result = await verified(verifier, subject)
    assert [(item.code, item.target, item.detail) for item in result.diagnostics] == [
        ("citation_missing", "claim 1", ""),
        ("evidence_not_found", "claim 2", "evidence d9"),
    ]


async def test_citation_verifier_reads_documents_from_the_evidence() -> None:
    subject = cited({"evidence_id": "faq-2", "quote": "교환은 고객센터로 문의하세요"})
    as_documents = [{"id": "faq-2", "text": "교환은 고객센터로 문의하세요.", "score": 0.8}]
    verifier = CitationVerifier("blocks.citation")
    assert (await verified(verifier, subject, [as_documents])).verdict is Verdict.PASS
    assert (await verified(verifier, subject, [as_documents[0]])).verdict is Verdict.PASS
    as_mapping = {"faq-2": "교환은 고객센터로 문의하세요."}
    assert (await verified(verifier, subject, [as_mapping])).verdict is Verdict.PASS
    other = await verified(verifier, subject, [{"id": "faq-1", "text": "환불은 7일 이내"}])
    assert codes(other) == ("evidence_not_found",)


async def test_citation_verifier_without_any_documents_cannot_judge() -> None:
    result = await verified(CitationVerifier("blocks.citation"), cited("d1"))
    assert result.verdict is Verdict.UNKNOWN
    assert codes(result) == ("evidence_missing",)


async def test_citation_verifier_does_not_judge_conflicting_evidence() -> None:
    subject = cited({"evidence_id": "d1", "quote": "revenue grew by 12 percent"})
    evidence = [{"id": "d1", "text": "revenue grew by 12 percent"}, {"d1": "revenue fell"}]
    result = await verified(CitationVerifier("blocks.citation"), subject, evidence)
    assert result.verdict is Verdict.UNKNOWN
    assert codes(result) == ("evidence_conflict",)


async def test_citation_verifier_ignores_whitespace_and_normalization_differences() -> None:
    documents = {"d1": "환불은 결제 후\n7일   이내에 가능합니다.", "d2": "Cafe\u0301 menu prices"}
    verifier = CitationVerifier("blocks.citation", documents)
    spread = cited({"evidence_id": "d1", "quote": " 결제 후 7일 이내에 "})
    composed = cited({"evidence_id": "d2", "quote": "Caf\u00e9 menu"})
    assert (await verified(verifier, spread)).verdict is Verdict.PASS
    assert (await verified(verifier, composed)).verdict is Verdict.PASS
    changed = await verified(verifier, cited({"evidence_id": "d1", "quote": "결제 후 3일 이내에"}))
    assert codes(changed) == ("quote_mismatch",)


async def test_grounding_verifier_asks_the_judge_with_subject_and_evidence() -> None:
    judge = scripted({"grounded": True}, name="judge")
    verifier = GroundingVerifier(
        "blocks.grounded", judge.provider, prompt="is it grounded?", field="a"
    )
    calls = FakeCalls(invoked={"grounded": True})
    result = await verified(verifier, {"a": "answer", "b": "ignored"}, [{"doc": 1}], calls)
    assert result.verdict is Verdict.PASS
    assert plain_asked(calls.asked) == [
        (
            "invoke",
            "judge",
            MODEL_ACTION,
            {
                "instruction": "is it grounded?",
                "input": {"subject": "answer", "evidence": [{"doc": 1}]},
                "parameters": {},
            },
        )
    ]


@pytest.mark.parametrize(
    ("judgement", "evidence", "verdict", "expected"),
    [
        ({"grounded": False}, [{"doc": 1}], Verdict.FAIL, ("not_grounded",)),
        ({"grounded": "yes"}, [{"doc": 1}], Verdict.UNKNOWN, ()),
        ({}, [{"doc": 1}], Verdict.UNKNOWN, ()),
        (["grounded"], [{"doc": 1}], Verdict.UNKNOWN, ()),
        ({"grounded": True}, [], Verdict.UNKNOWN, ("evidence_missing",)),
    ],
)
async def test_grounding_verifier_fail_and_unknown_cases(
    judgement: Any, evidence: list[Any], verdict: Verdict, expected: tuple[str, ...]
) -> None:
    judge = scripted({"grounded": True}, name="judge")
    calls = FakeCalls(invoked=judgement)
    result = await verified(
        GroundingVerifier("blocks.g", judge.provider, prompt="p"), "s", evidence, calls
    )
    assert result.verdict is verdict
    assert codes(result) == expected
    assert len(calls.asked) == (1 if evidence else 0)


@pytest.mark.parametrize(
    "subject",
    ["made up", {"answr": "made up"}, {"other": {"answer": "x"}}, {}, None],
)
async def test_grounding_verifier_fails_without_asking_when_the_field_is_missing(
    subject: Any,
) -> None:
    judge = scripted({"grounded": True}, name="judge")
    calls = FakeCalls(invoked={"grounded": True})
    verifier = GroundingVerifier("blocks.grounded", judge.provider, field="answer")
    result = await verified(verifier, subject, [{"doc": 1}], calls)
    assert result.verdict is Verdict.FAIL
    assert [(item.code, item.target) for item in result.diagnostics] == [
        ("field_missing", "answer")
    ]
    assert calls.asked == []


async def test_grounding_verifier_asks_about_a_present_null_field() -> None:
    judge = scripted({"grounded": True}, name="judge")
    calls = FakeCalls(invoked={"grounded": False})
    verifier = GroundingVerifier("blocks.grounded", judge.provider, field="answer.text")
    result = await verified(verifier, {"answer": {"text": None}}, [{"doc": 1}], calls)
    assert codes(result) == ("not_grounded",)
    assert calls.asked[0][3]["input"]["subject"] is None


@pytest.mark.parametrize(
    ("grounded", "verdict", "decision"),
    [(True, Verdict.PASS, ReleaseDecision.RELEASE), (False, Verdict.FAIL, None)],
)
async def test_grounding_verifier_gates_a_release_through_the_runtime_judge(
    grounded: bool, verdict: Verdict, decision: ReleaseDecision | None
) -> None:
    writer = scripted({"text": "Revenue grew 12 percent."}, name="writer")
    judge = scripted({"grounded": grounded}, name="judge")
    verifier = GroundingVerifier("blocks.grounded", judge.provider, prompt="judge", field="answer")
    checked: list[Verdict] = []

    @agent(requires=["blocks.grounded"])
    async def answerer(ctx: Any) -> Any:
        text = await generate(ctx, "answer", DOCUMENTS["d1"], model=writer.provider)
        answer = {"answer": text}
        checked.append(await ctx.verify("blocks.grounded", answer, [{"d1": DOCUMENTS["d1"]}]))
        return await ctx.release(answer)

    async with running(
        writer.provider, judge.provider, agents=[answerer], verifiers=[verifier]
    ) as ctx:
        released = await answerer(ctx)
    assert checked == [verdict]
    if decision is None:
        assert released.decision is not ReleaseDecision.RELEASE
        assert released.content is None
    else:
        assert released.decision is decision
    assert writer.calls == 1
    assert judge.requests[0].input == {
        "subject": "Revenue grew 12 percent.",
        "evidence": [{"d1": DOCUMENTS["d1"]}],
    }


@pytest.mark.parametrize("prompt", [None, ""])
async def test_grounding_verifier_without_a_prompt_uses_the_default(prompt: str | None) -> None:
    judge = scripted({"grounded": True}, name="judge")
    calls = FakeCalls(invoked={"grounded": True})
    verifier = GroundingVerifier("blocks.grounded", judge.provider, prompt=prompt)
    await verified(verifier, "answer", [{"doc": 1}], calls)
    assert calls.asked[0][3]["instruction"] == GROUNDING_PROMPT


@pytest.mark.parametrize("quote", ["5 million dollars", "500 USD.", "30 USD in fees"])
async def test_citation_verifier_refuses_a_quote_that_starts_inside_a_number(quote: str) -> None:
    documents = {"d1": "Revenue was 1.5 million dollars. Cap 1,500 USD. Fee is -30 USD in fees."}
    subject = cited({"evidence_id": "d1", "quote": quote})
    result = await verified(CitationVerifier("blocks.citation", documents), subject)
    assert codes(result) == ("quote_mismatch",)


async def test_a_citation_without_an_evidence_id_never_matches_a_document_named_none() -> None:
    documents = {"None": "The quarterly revenue grew by 12 percent in Seoul."}
    subject = cited({"quote": "revenue grew by 12 percent"})
    result = await verified(CitationVerifier("blocks.citation", documents), subject)
    assert [(item.code, item.detail) for item in result.diagnostics] == [
        ("evidence_not_found", "no evidence id")
    ]
