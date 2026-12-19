from typing import Any, cast

import pytest

from tystio.agent import App
from tystio.agent.sdk import (
    Context,
    Diagnostic,
    ReleaseDecision,
    ReleaseResult,
    SdkError,
    Verdict,
    VerificationResult,
    VerifierSignatureError,
)


def app_with(check: Any, dimension: str = "answer.cited") -> App:
    app = App.development(audit=None, banner=False, summary=False)
    app.check(dimension)(check)

    @app.agent(requires=[dimension])
    async def chat(ctx: Context, sources: list[str]) -> ReleaseResult:
        return await ctx.release({"answer": "x"}, evidence=sources)

    return app


def sync_bool(value: Any, evidence: list[Any]) -> bool:
    return bool(evidence)


async def async_bool(value: Any, evidence: list[Any]) -> bool:
    return bool(evidence)


def sync_str(value: Any, evidence: list[Any]) -> str:
    return "" if evidence else "sources_missing"


async def async_str(value: Any, evidence: list[Any]) -> str:
    return "" if evidence else "sources_missing"


@pytest.mark.parametrize("check", [sync_bool, async_bool])
async def test_a_bool_check_passes_and_fails_with_a_dimension_diagnostic(check: Any) -> None:
    app = app_with(check)
    passed = await app.arun("chat", sources=["a"])
    assert passed.decision is ReleaseDecision.RELEASE
    failed = await app.arun("chat", sources=[])
    assert failed.decision is ReleaseDecision.BLOCK
    assert failed.diagnostics == (Diagnostic("answer.cited_failed", target="answer.cited"),)


@pytest.mark.parametrize("check", [sync_str, async_str])
async def test_a_str_check_fails_with_that_diagnostic_code(check: Any) -> None:
    app = app_with(check)
    failed = await app.arun("chat", sources=[])
    assert failed.decision is ReleaseDecision.BLOCK
    assert [d.code for d in failed.diagnostics] == ["sources_missing"]


async def test_an_empty_str_is_a_failure_with_the_default_code() -> None:
    def empty(value: Any, evidence: list[Any]) -> str:
        return ""

    failed = await app_with(empty).arun("chat", sources=["a"])
    assert [d.code for d in failed.diagnostics] == ["answer.cited_failed"]


async def test_verdicts_and_verification_results_are_passed_through() -> None:
    def verdict(value: Any, evidence: list[Any]) -> Verdict:
        return Verdict.PASS

    def result(value: Any, evidence: list[Any]) -> VerificationResult:
        return VerificationResult(Verdict.FAIL, (Diagnostic("custom_code", detail="why"),))

    async def unknown(value: Any, evidence: list[Any]) -> Verdict:
        return Verdict.UNKNOWN

    assert (await app_with(verdict).arun("chat", sources=[])).decision is ReleaseDecision.RELEASE
    failed = await app_with(result).arun("chat", sources=[])
    assert failed.decision is ReleaseDecision.BLOCK
    assert failed.diagnostics == (Diagnostic("custom_code", detail="why"),)
    assert (await app_with(unknown).arun("chat", sources=[])).decision is ReleaseDecision.ABSTAIN


async def test_the_check_receives_python_values_not_snapshots() -> None:
    seen: list[tuple[Any, list[Any]]] = []

    def record(value: Any, evidence: list[Any]) -> bool:
        seen.append((value, evidence))
        return True

    await app_with(record).arun("chat", sources=["s1", "s2"])
    assert seen == [({"answer": "x"}, ["s1", "s2"])]


async def test_an_unsupported_return_type_never_releases() -> None:
    def none_returned(value: Any, evidence: list[Any]) -> Any:
        return None

    app = app_with(none_returned)
    result = await app.arun("chat", sources=["a"])
    assert result.decision is not ReleaseDecision.RELEASE


def test_the_outcome_conversion_names_the_check() -> None:
    from tystio.agent.app.checks import outcome_of

    with pytest.raises(SdkError, match="'oops' returned NoneType"):
        outcome_of(None, "answer.cited", "oops")


def test_a_check_with_the_wrong_shape_is_refused_at_declaration() -> None:
    app = App.development(audit=None, banner=False)

    def one_parameter(value: Any) -> bool:
        return True

    with pytest.raises(VerifierSignatureError):
        app.check("answer.cited")(cast(Any, one_parameter))


def test_the_check_is_a_verifier_with_its_dimension_and_options() -> None:
    app = App.development(audit=None, banner=False)

    @app.check("answer.cited", verifier_id="cite-check", version="2", needs_evidence=True)
    def cited(value: Any, evidence: list[Any]) -> bool:
        return True

    assert cited.dimension_id == "answer.cited"
    assert cited.verifier_id == "cite-check"
    assert cited.verifier_version == "2"
    assert cited.needs_evidence
    assert not cited.mediated

    with pytest.raises(SdkError, match="already registered"):
        app.check("answer.cited", verifier_id="cite-check", version="2")(sync_bool)


async def test_needs_evidence_makes_a_missing_source_unknown() -> None:
    app = App.development(audit=None, banner=False, summary=False)

    @app.check("answer.cited", needs_evidence=True)
    def cited(value: Any, evidence: list[Any]) -> bool:
        return True

    @app.agent(requires=["answer.cited"])
    async def chat(ctx: Context, sources: list[str]) -> ReleaseResult:
        return await ctx.release({"answer": "x"}, evidence=sources)

    assert (await app.arun(chat, sources=[])).decision is ReleaseDecision.ABSTAIN
    assert (await app.arun(chat, sources=["a"])).decision is ReleaseDecision.RELEASE


@pytest.mark.parametrize("dimension", ["boom", "Answer.Present", "answer.present.extra", ""])
def test_a_malformed_dimension_is_refused_where_the_check_is_declared(dimension: str) -> None:
    app = App.development(audit=None, banner=False, summary=False)
    with pytest.raises(SdkError, match="must be '<namespace>.<name>'"):
        app.check(dimension)(sync_bool)


def test_a_malformed_required_dimension_is_refused_where_the_agent_is_declared() -> None:
    app = App.development(audit=None, banner=False, summary=False)

    async def chat(ctx: Context) -> None:
        return None

    with pytest.raises(SdkError, match=r"requires: \['boom'\] must be"):
        app.agent(requires=["boom"])(chat)
