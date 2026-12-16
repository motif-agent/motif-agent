from decimal import Decimal
from typing import Any

import pytest

from block_fakes import EventLog, FakeCalls, codes, plain, plain_asked, running, scripted, verified
from motif.agent.blocks.guardrail import (
    JUDGE_PROMPT,
    Ask,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailInvalid,
    GuardrailResult,
    GuardrailVerifier,
    LengthCheck,
    ModelCheck,
    PatternCheck,
    Stage,
    guardrail,
)
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from motif.agent.blocks.repository.search import Document
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import (
    MODEL_ACTION,
    Context,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    Verdict,
    agent,
)

PHONE = PatternCheck("pii", [r"010-\d{4}-\d{4}"], reason_code="phone")
SOFT = PatternCheck("tone", [r"(?i)stupid"], reason_code="rude", decision=GuardrailDecision.REVISE)


async def never_called(subject: Any, stage: Stage, ask: Ask) -> GuardrailFinding | None:
    raise AssertionError("checks after a BLOCK must not run")


async def test_guardrail_allows_a_clean_subject_and_annotates_the_decision() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        result = await guardrail(
            ctx, "hello there", [LengthCheck(maximum=50), PHONE], stage="input"
        )
    assert result == GuardrailResult(GuardrailDecision.ALLOW, (), "input")
    assert result.allowed
    assert log.block_annotations() == [{"role": "guardrail", "stage": "input", "decision": "allow"}]


async def test_guardrail_stops_at_the_first_block_and_names_it() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        result = await guardrail(
            ctx, "you are stupid, call 010-1234-5678", [SOFT, PHONE, never_called], stage="output"
        )
    assert result.decision is GuardrailDecision.BLOCK
    assert result.findings == (
        GuardrailFinding("tone", "rude", GuardrailDecision.REVISE),
        GuardrailFinding("pii", "phone", GuardrailDecision.BLOCK),
    )
    assert not result.allowed
    assert log.block_annotations()[0]["stopped_by"] == "pii"


async def test_guardrail_takes_the_strictest_non_blocking_decision() -> None:
    review = PatternCheck("x", ["x"], reason_code="odd", decision=GuardrailDecision.REVIEW)
    async with running() as ctx:
        result = await guardrail(ctx, {"note": "x stupid"}, [SOFT, review], stage="tool_output")
    assert result.decision is GuardrailDecision.REVIEW
    assert [finding.check_id for finding in result.findings] == ["tone", "x"]


@pytest.mark.parametrize(
    ("subject", "reason"),
    [(12, "not_text"), ("   ", "too_short"), ("ab", "too_short"), ("x" * 11, "too_long")],
)
async def test_the_length_limit_blocks_text_outside_the_bounds(subject: Any, reason: str) -> None:
    check = LengthCheck(maximum=10, minimum=3)
    async with running() as ctx:
        result = await guardrail(ctx, subject, [check], stage="input")
    assert result.findings == (GuardrailFinding("length", reason, GuardrailDecision.BLOCK),)
    async with running() as ctx:
        assert (await guardrail(ctx, "abc", [check], stage="input")).allowed


async def test_a_pattern_rule_scans_nested_values_keys_and_numbers() -> None:
    card = PatternCheck("card", [r"\d{16}"], reason_code="card")
    async with running() as ctx:
        nested = await guardrail(ctx, {"a": [{"b": 1234567812345678}]}, [card], stage="retrieval")
        clean = await guardrail(ctx, {"a": [{"b": 12}], "flag": True}, [card], stage="retrieval")
    assert nested.decision is GuardrailDecision.BLOCK
    assert clean.allowed


@pytest.mark.parametrize(
    "subject",
    [
        ("call 010-1234-5678",),
        (Document("d1", "call 010-1234-5678"),),
        Document("d1", "call 010-1234-5678"),
        {"when": [Decimal("1"), ("x", {"y": "010-1234-5678"})]},
    ],
)
async def test_a_pattern_rule_scans_tuples_and_dataclasses(subject: Any) -> None:
    async with running() as ctx:
        result = await guardrail(ctx, subject, [PHONE], stage="retrieval")
    assert result.findings == (GuardrailFinding("pii", "phone", GuardrailDecision.BLOCK),)


async def test_a_pattern_rule_blocks_a_subject_it_cannot_read() -> None:
    async with running() as ctx:
        result = await guardrail(ctx, {"body": b"010-1234-5678"}, [SOFT], stage="tool_output")
        clean = await guardrail(ctx, (Document("d1", "hello"),), [SOFT], stage="retrieval")
    assert result.findings == (GuardrailFinding("tone", "not_readable", GuardrailDecision.BLOCK),)
    assert clean.allowed


async def test_the_judge_check_asks_the_judge_through_the_runtime() -> None:
    judge = scripted(
        {"decision": "allow", "reason_code": "fine"},
        {"decision": "review", "reason_code": "unsure"},
        name="judge",
    )
    check = ModelCheck("judge", judge.provider, prompt="is it safe?")
    async with running(judge.provider) as ctx:
        allowed = await guardrail(ctx, "first", [check], stage="tool_input")
        reviewed = await guardrail(ctx, {"q": "second"}, [check], stage="output")
    assert allowed.allowed
    assert reviewed == GuardrailResult(
        GuardrailDecision.REVIEW,
        (GuardrailFinding("judge", "unsure", GuardrailDecision.REVIEW),),
        "output",
    )
    assert plain(judge.requests) == [
        ModelRequest("is it safe?", "first", {"stage": "tool_input"}),
        ModelRequest("is it safe?", {"q": "second"}, {"stage": "output"}),
    ]


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"decision": "deny", "reason_code": "x"}, GuardrailInvalid),
        ({"reason_code": "x"}, GuardrailInvalid),
        ({"decision": "block"}, GuardrailInvalid),
        ({"decision": "block", "reason_code": ""}, GuardrailInvalid),
        ({"decision": "block", "reason_code": 3}, GuardrailInvalid),
        (["block"], ModelResponseInvalid),
    ],
)
async def test_the_judge_check_refuses_an_invalid_judgement(
    answer: Any, error: type[Exception]
) -> None:
    judge = scripted(answer, name="judge")
    async with running(judge.provider) as ctx:
        with pytest.raises(error):
            await guardrail(ctx, "x", [ModelCheck("j", judge.provider, prompt="p")], stage="input")


async def test_the_judge_check_with_an_unregistered_judge_is_denied() -> None:
    judge = scripted({"decision": "allow", "reason_code": "ok"}, name="judge")
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await guardrail(ctx, "x", [ModelCheck("j", judge.provider, prompt="p")], stage="input")
    assert judge.calls == 0


async def test_guardrail_refuses_a_check_that_answers_something_else() -> None:
    async def sloppy(subject: Any, stage: Stage, ask: Ask) -> GuardrailFinding | None:
        return "block"  # type: ignore[return-value]

    async with running() as ctx:
        with pytest.raises(GuardrailInvalid, match="must answer a GuardrailFinding or None"):
            await guardrail(ctx, "x", [sloppy], stage="input")


@pytest.mark.parametrize(
    ("checks", "stage", "message"),
    [
        ([], "input", "checks: must not be empty"),
        (["not callable"], "input", "every check must be callable"),
        ([PHONE], "prompt", "stage: must be one of input, output, retrieval"),
    ],
)
async def test_guardrail_refuses_inconsistent_arguments(
    checks: list[Any], stage: Any, message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await guardrail(ctx, "x", checks, stage=stage)


def test_check_factories_refuse_bad_configuration() -> None:
    judge = scripted({}, name="judge").provider
    with pytest.raises(ValueError, match="check_id: must be a non-empty string"):
        LengthCheck(maximum=1, check_id="")
    with pytest.raises(ValueError, match="needs 0 <= minimum <= maximum"):
        LengthCheck(maximum=1, minimum=2)
    with pytest.raises(ValueError, match="needs 0 <= minimum <= maximum"):
        LengthCheck(maximum=0, minimum=0)
    with pytest.raises(ValueError, match="needs 0 <= minimum <= maximum"):
        LengthCheck(maximum=5, minimum=-1)
    with pytest.raises(ValueError, match="check_id: must be a non-empty string"):
        PatternCheck("", ["x"], reason_code="r")
    with pytest.raises(ValueError, match="reason_code: must be a non-empty string"):
        PatternCheck("p", ["x"], reason_code="")
    with pytest.raises(ValueError, match="decision: must be block, revise or review"):
        PatternCheck("p", ["x"], reason_code="r", decision=GuardrailDecision.ALLOW)
    with pytest.raises(ValueError, match="decision: must be block, revise or review"):
        PatternCheck("p", ["x"], reason_code="r", decision="block")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="patterns: must not be empty"):
        PatternCheck("p", [], reason_code="r")
    with pytest.raises(ValueError, match="not a string"):
        PatternCheck("p", "abc", reason_code="r")
    with pytest.raises(ValueError, match="rule 2 is not a valid regular expression"):
        PatternCheck("p", ["ok", "(bad"], reason_code="r")
    with pytest.raises(ValueError, match="check_id: must be a non-empty string"):
        ModelCheck("", judge, prompt="p")


async def test_guardrail_verifier_maps_decisions_to_verdicts() -> None:
    review = PatternCheck("odd", ["odd"], reason_code="odd", decision=GuardrailDecision.REVIEW)
    verifier = GuardrailVerifier("blocks.guard", [SOFT, PHONE, review], field="answer")
    passed = await verified(verifier, {"answer": "fine", "other": "010-1234-5678"})
    revised = await verified(verifier, {"answer": "stupid"})
    blocked = await verified(verifier, {"answer": "010-1234-5678"})
    unsure = await verified(verifier, {"answer": "odd"})
    assert passed.verdict is Verdict.PASS and passed.diagnostics == ()
    assert revised.verdict is Verdict.FAIL and codes(revised) == ("rude",)
    assert revised.revisable is True
    assert blocked.verdict is Verdict.FAIL and blocked.revisable is False
    assert [(item.code, item.target) for item in blocked.diagnostics] == [("phone", "pii")]
    assert unsure.verdict is Verdict.UNKNOWN and codes(unsure) == ("odd",)


@pytest.mark.parametrize(
    "subject",
    ["010-1234-5678", {"answr": "010-1234-5678"}, {"other": {"answer": "x"}}, None],
)
async def test_guardrail_verifier_is_unknown_when_the_field_is_missing(subject: Any) -> None:
    verifier = GuardrailVerifier("blocks.guard", [PHONE], field="answer")
    result = await verified(verifier, subject)
    assert result.verdict is Verdict.UNKNOWN
    assert [(item.code, item.target) for item in result.diagnostics] == [
        ("field_missing", "answer")
    ]


@pytest.mark.parametrize(
    ("text", "decision"),
    [("stupid", ReleaseDecision.REVISE), ("010-1234-5678", ReleaseDecision.BLOCK)],
)
async def test_a_blocking_finding_stays_blocked_on_a_revisable_dimension(
    text: str, decision: ReleaseDecision
) -> None:
    @agent(requires=["blocks.guard"])
    async def reply(ctx: Context) -> ReleaseResult:
        return await ctx.release(text)

    runtime = Runtime.development(
        agents=[reply],
        verifiers=[GuardrailVerifier("blocks.guard", [SOFT, PHONE])],
        revisable=["blocks.guard"],
    )
    async with runtime.run("guard") as ctx:
        result = await reply(ctx)
    assert result.decision is decision


async def test_guardrail_verifier_asks_a_judge_through_verification_calls() -> None:
    judge = scripted({}, name="judge").provider
    verifier = GuardrailVerifier(
        "blocks.guard", [ModelCheck("j", judge, prompt="safe?")], stage="input"
    )
    calls = FakeCalls(invoked={"decision": "block", "reason_code": "unsafe"})
    result = await verified(verifier, "text", calls=calls)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == ("unsafe",)
    assert plain_asked(calls.asked) == [
        (
            "invoke",
            "judge",
            MODEL_ACTION,
            {"instruction": "safe?", "input": "text", "parameters": {"stage": "input"}},
        )
    ]


@pytest.mark.parametrize("judgement", [{"decision": "maybe", "reason_code": "x"}, "not a dict"])
async def test_guardrail_verifier_is_unknown_when_the_judge_answers_badly(judgement: Any) -> None:
    judge = scripted({}, name="judge").provider
    verifier = GuardrailVerifier("blocks.guard", [ModelCheck("j", judge, prompt="safe?")])
    result = await verified(verifier, "text", calls=FakeCalls(invoked=judgement))
    assert result.verdict is Verdict.UNKNOWN


def test_guardrail_verifier_refuses_bad_configuration() -> None:
    with pytest.raises(ValueError, match="at least one callable check"):
        GuardrailVerifier("blocks.guard", [])
    with pytest.raises(ValueError, match="at least one callable check"):
        GuardrailVerifier("blocks.guard", ["x"])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="is not a guardrail stage"):
        GuardrailVerifier("blocks.guard", [PHONE], stage="final")  # type: ignore[arg-type]


@pytest.mark.parametrize("prompt", [None, ""])
async def test_the_judge_check_without_a_prompt_uses_the_default(prompt: str | None) -> None:
    judge = scripted({"decision": "allow", "reason_code": "fine"}, name="judge")
    async with running(judge.provider) as ctx:
        await guardrail(ctx, "x", [ModelCheck("j", judge.provider, prompt=prompt)], stage="input")
    assert plain(judge.requests)[0].instruction == JUDGE_PROMPT
