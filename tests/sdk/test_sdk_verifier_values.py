import logging
import warnings
from typing import Any

import pytest

from motif.agent.core.assurance.receipt import VerificationCalls
from motif.agent.core.digest import Snapshot, snapshot_of
from motif.agent.sdk import (
    MODEL_ACTION,
    Context,
    Diagnostic,
    OperationKind,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    Verdict,
    VerifierSignatureError,
    agent,
    verifier,
)
from motif.agent.sdk.execution.runtime import services_of
from motif.agent.sdk.testing import RecordedEvents

Evidence = tuple[Snapshot, ...]


def test_plain_verifiers_are_inferred_without_warning() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")

        @verifier("v.plain")
        def plain(subject: Snapshot, evidence: Evidence) -> Verdict:
            return Verdict.PASS

        @verifier("v.aplain")
        async def aplain(subject: Snapshot, evidence: Evidence) -> Verdict:
            return Verdict.PASS

    assert not plain.mediated
    assert not aplain.mediated


def test_a_three_parameter_verifier_must_declare_mediation() -> None:
    async def judged(calls: VerificationCalls, subject: Snapshot, evidence: Evidence) -> Verdict:
        return Verdict.PASS

    with pytest.raises(VerifierSignatureError, match="'judged' takes .* mediated=True"):
        verifier("v.judged")(judged)
    assert verifier("v.judged", mediated=True)(judged).mediated


def test_explicit_declarations_do_not_warn() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")

        @verifier("v.sync", mediated=True)
        def sync_mediated(calls: Any, subject: Snapshot, evidence: Evidence) -> Verdict:
            return Verdict.PASS

        @verifier("v.async", mediated=True)
        async def async_mediated(calls: Any, subject: Snapshot, evidence: Evidence) -> Verdict:
            return Verdict.PASS

        @verifier("v.two", mediated=False)
        def two(subject: Snapshot, evidence: Evidence) -> Verdict:
            return Verdict.PASS

    assert sync_mediated.mediated and async_mediated.mediated and not two.mediated


def test_a_mismatched_explicit_declaration_is_refused() -> None:
    def two(subject: Snapshot, evidence: Evidence) -> Verdict:
        return Verdict.PASS

    def three(calls: Any, subject: Snapshot, evidence: Evidence) -> Verdict:
        return Verdict.PASS

    with pytest.raises(
        VerifierSignatureError, match=r"^sdk/agents/verifier_shape.py: verifier: 'two'"
    ):
        verifier("v.bad", mediated=True)(two)
    with pytest.raises(VerifierSignatureError, match="'three'"):
        verifier("v.bad", mediated=False)(three)


@pytest.mark.parametrize("arity", [0, 1, 4])
def test_ambiguous_arity_is_refused(arity: int) -> None:
    namespace: dict[str, Any] = {}
    names = ", ".join(f"a{i}" for i in range(arity))
    exec(f"def check({names}): return None", namespace)
    with pytest.raises(VerifierSignatureError, match="ambiguous"):
        verifier("v.ambiguous")(namespace["check"])


def test_a_star_args_verifier_is_ambiguous_unless_declared() -> None:
    def check(*args: Any) -> Verdict:
        return Verdict.PASS

    with pytest.raises(VerifierSignatureError, match="ambiguous"):
        verifier("v.star")(check)
    assert verifier("v.star", mediated=False)(check).mediated is False


async def test_sync_and_async_verifiers_both_run() -> None:
    @verifier("v.sync", mediated=False)
    def sync_check(subject: Snapshot, evidence: Evidence) -> Verdict:
        return Verdict.PASS

    @verifier("v.async", mediated=False)
    async def async_check(subject: Snapshot, evidence: Evidence) -> Verdict:
        return Verdict.FAIL

    @verifier("v.msync", mediated=True)
    def msync(calls: Any, subject: Snapshot, evidence: Evidence) -> Verdict:
        return Verdict.PASS

    @agent(requires=["v.sync", "v.async", "v.msync"])
    async def run(ctx: Context) -> tuple[Verdict, Verdict, Verdict]:
        return (
            await ctx.verify("v.sync", {"a": 1}),
            await ctx.verify("v.async", {"a": 1}),
            await ctx.verify("v.msync", {"a": 1}),
        )

    runtime = Runtime.development(agents=[run], verifiers=[sync_check, async_check, msync])
    async with runtime.run("r") as ctx:
        assert await run(ctx) == (Verdict.PASS, Verdict.FAIL, Verdict.PASS)


async def test_a_verifier_exception_is_unknown_with_a_type_only_diagnostic(
    caplog: pytest.LogCaptureFixture,
) -> None:
    @verifier("v.boom")
    def boom(subject: Snapshot, evidence: Evidence) -> Verdict:
        raise KeyError("secret-detail")

    @agent(requires=["v.boom"])
    async def run(ctx: Context) -> ReleaseResult:
        return await ctx.release({"a": 1})

    runtime = Runtime.development(agents=[run], verifiers=[boom])
    with caplog.at_level(logging.WARNING):
        async with runtime.run("r") as ctx:
            result = await run(ctx)
    assert result.decision is not ReleaseDecision.RELEASE
    diagnostics = _all_diagnostics(runtime)
    assert Diagnostic("verifier_error", target="boom", detail="KeyError") in diagnostics
    assert all("secret-detail" not in d.detail for d in diagnostics)


def _all_diagnostics(runtime: Runtime) -> list[Diagnostic]:
    return [d for ds in services_of(runtime)._receipt_issuer.diagnostics.values() for d in ds]


async def test_a_class_verifier_exception_gets_the_same_diagnostic() -> None:
    class Exploding:
        verifier_id = "exploding"
        verifier_version = "1"
        dimension_id = "v.class"

        async def verify(
            self, calls: VerificationCalls, subject: Snapshot, evidence: Evidence
        ) -> Verdict:
            raise ValueError("nope")

    @agent(requires=["v.class"])
    async def run(ctx: Context) -> Verdict:
        return await ctx.verify("v.class", {"a": 1})

    runtime = Runtime.development(agents=[run], verifiers=[Exploding()])
    async with runtime.run("r") as ctx:
        assert await run(ctx) is Verdict.UNKNOWN
    diagnostics = _all_diagnostics(runtime)
    assert diagnostics == [Diagnostic("verifier_error", target="exploding", detail="ValueError")]


async def test_needs_evidence_skips_the_function_without_evidence() -> None:
    invoked: list[int] = []

    @verifier("v.ev", needs_evidence=True)
    def needs(subject: Snapshot, evidence: Evidence) -> Verdict:
        invoked.append(len(evidence))
        return Verdict.PASS

    @agent(requires=["v.ev"])
    async def run(ctx: Context) -> tuple[Verdict, Verdict, ReleaseResult]:
        missing = await ctx.verify("v.ev", {"a": 1})
        present = await ctx.verify("v.ev", {"a": 1}, evidence=[{"src": 1}])
        return missing, present, await ctx.release({"b": 2})

    events = RecordedEvents()
    runtime = Runtime.development(agents=[run], verifiers=[needs], observers=[events])
    async with runtime.run("r") as ctx:
        missing, present, released = await run(ctx)
    assert (missing, present) == (Verdict.UNKNOWN, Verdict.PASS)
    assert invoked == [1]
    assert released.decision is not ReleaseDecision.RELEASE
    assert released.reason == "unknown:v.ev"
    assert Diagnostic("evidence_missing", target="v.ev") in _all_diagnostics(runtime)
    codes = [
        e.attributes.get("diagnostic_codes")
        for e in events.events
        if e.event_type.value == "verification.completed"
    ]
    assert codes == ["evidence_missing", "", "evidence_missing"]


async def test_release_evidence_is_checked_even_after_a_verify_with_other_evidence() -> None:
    seen: list[tuple[str, int]] = []

    @verifier("v.ev", needs_evidence=True)
    def needs(subject: Snapshot, evidence: Evidence) -> Verdict:
        seen.append(("release", len(evidence)))
        return Verdict.PASS

    @agent(requires=["v.ev"])
    async def with_evidence(ctx: Context) -> ReleaseResult:
        return await ctx.release({"a": 1}, evidence=[{"src": 1}, {"src": 2}])

    @agent(requires=["v.ev"])
    async def verified_first(ctx: Context) -> tuple[Verdict, ReleaseResult]:
        first = await ctx.verify("v.ev", {"a": 1}, evidence=[{"src": 9}])
        return first, await ctx.release({"a": 1}, evidence=[{"src": 1}, {"src": 2}])

    runtime = Runtime.development(agents=[with_evidence, verified_first], verifiers=[needs])
    async with runtime.run("r1") as ctx:
        result = await with_evidence(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert seen == [("release", 2)]
    seen.clear()
    async with runtime.run("r2") as ctx:
        first, result = await verified_first(ctx)
    assert first is Verdict.PASS
    assert result.decision is ReleaseDecision.RELEASE
    assert seen == [("release", 1), ("release", 2)]


def test_snapshot_value_is_decoded_fresh_each_time() -> None:
    snapshot = snapshot_of({"a": [1, 2]})
    first = snapshot.value
    first["a"].append(3)
    first["b"] = 1
    assert snapshot.value == {"a": [1, 2]}
    assert snapshot.value is not snapshot.value
    assert snapshot.content == b'{"a":[1,2]}'


def test_release_result_value_decodes_content_or_none() -> None:
    withheld = ReleaseResult(ReleaseDecision.BLOCK, None, "x")
    assert withheld.value is None
    released = ReleaseResult(ReleaseDecision.RELEASE, b'{"a":1}', "ok")
    mutated = released.value
    mutated["a"] = 2
    assert released.value == {"a": 1}
    assert released.content == b'{"a":1}'


async def test_ctx_model_matches_invoke_audit_events() -> None:
    async def echo(value: Any) -> Any:
        return {"echo": value}

    async def trail(use_alias: bool) -> tuple[Any, list[tuple[str, str, str, str]]]:
        sink = RecordedEvents()
        runtime = Runtime.development(models={"chat": echo}, observers=[sink])
        async with runtime.run("r") as ctx:
            if use_alias:
                answer = await ctx.model("chat", {"q": 1})
            else:
                answer = await ctx.invoke(OperationKind.MODEL_CALL, "chat", MODEL_ACTION, {"q": 1})
        events = [
            (e.event_type.value, str(e.target), str(e.decision), str(e.reason_code))
            for e in sink.events
        ]
        return answer, events

    alias_answer, alias_events = await trail(True)
    plain_answer, plain_events = await trail(False)
    assert alias_answer == plain_answer == {"echo": {"q": 1}}
    assert alias_events == plain_events
    assert any(kind == "operation.completed" for kind, *_ in alias_events)


def test_the_sdk_exports_the_beginner_names() -> None:
    import motif.agent.sdk as sdk

    expected = {
        "Runtime",
        "Context",
        "agent",
        "block",
        "register",
        "verifier",
        "Verdict",
        "VerificationResult",
        "Diagnostic",
        "Snapshot",
        "ReleaseDecision",
        "ReleaseResult",
        "OutputGate",
        "GateMode",
        "SdkError",
        "SdkWarning",
        "VerifierSignatureError",
        "MediationDenied",
        "OperationKind",
        "MODEL_ACTION",
    }
    assert expected <= set(sdk.__all__)
    assert all(hasattr(sdk, name) for name in expected)


class DictRecords:
    def __init__(self) -> None:
        self.held: dict[str, dict[str, object]] = {}

    def put(self, key: str, value: Any) -> None:
        self.held[key] = dict(value)

    def get(self, key: str) -> Any:
        return self.held.get(key)


async def test_recall_diagnostics_reads_the_store_a_new_runtime_shares() -> None:
    from motif.agent.sdk import PolicyLayer, SecurityConfig
    from motif.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry

    @verifier("v.stored")
    def failing(subject: Snapshot, evidence: Evidence) -> Verdict:
        raise KeyError("hidden")

    def runtime(records: DictRecords) -> Runtime:
        return Runtime.local(
            registry=declared_registry([], [failing], {"v.stored"}),
            verifiers=[failing],
            policy_layers=[
                PolicyLayer(DEVELOPMENT_LAYER, required_dimensions=frozenset({"v.stored"}))
            ],
            security=SecurityConfig.development(),
            diagnostic_records=records,
        )

    records = DictRecords()
    first = runtime(records)
    async with first.run("r") as ctx:
        assert await ctx.verify("v.stored", {"a": 1}) is Verdict.UNKNOWN
    (receipt,) = services_of(first)._receipt_issuer.diagnostics
    expected = (Diagnostic("verifier_error", target="failing", detail="KeyError"),)
    assert first.recall_diagnostics(receipt.tag) == expected
    assert runtime(records).recall_diagnostics(receipt.tag) == expected
    assert runtime(DictRecords()).recall_diagnostics(receipt.tag) == ()
