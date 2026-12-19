import asyncio
import json
import threading
import warnings
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from tystio.agent.cli.run import print_result
from tystio.agent.devtools.audit_spans import trace_audit_as_spans
from tystio.agent.devtools.span_trace import span_trace_mermaid, span_trace_tree
from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk import (
    MODEL_ACTION,
    AssuranceRegistry,
    Diagnostic,
    GateMode,
    Operation,
    OperationKind,
    OutputGate,
    Protection,
    ProtectionStatus,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkError,
    SdkWarning,
    SecurityConfig,
    SecurityConfigurationError,
    Snapshot,
    Verdict,
    VerificationResult,
    verifier,
)
from tystio.agent.sdk.release.verification import is_shortfall
from waiting import run_ready_tasks

GROUNDED = "answer.grounded"


class Recorded:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)

    def of(self, event_type: AuditEventType) -> list[AuditEvent]:
        return [e for e in self.events if e.event_type is event_type]


@verifier("answer.ok", verifier_id="always-fail")
def always_fail(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    return VerificationResult(Verdict.FAIL, (Diagnostic("bad"),))


@verifier(GROUNDED, verifier_id="grounded")
def grounded(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if not evidence:
        return VerificationResult(Verdict.UNKNOWN, (Diagnostic("no_evidence"),))
    answer = json.loads(subject.content)["answer"]
    documents = " ".join(json.loads(item.content)["text"] for item in evidence)
    if answer in documents:
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("unsupported", "answer"),))


async def release_once(runtime: Runtime, value: Any = None) -> ReleaseResult:
    async with runtime.run("run-1") as ctx:
        return await ctx.release(value if value is not None else {"answer": "x"})


def test_an_unrequired_verifier_warns_that_release_will_not_run_it() -> None:
    with pytest.warns(SdkWarning, match="'always-fail' .* is never required"):
        runtime = Runtime.development(verifiers=[always_fail])
    assert asyncio.run(release_once(runtime)).decision is ReleaseDecision.RELEASE


def test_require_makes_release_run_the_verifier() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        runtime = Runtime.development(verifiers=[always_fail], require=["answer.ok"])
    result = asyncio.run(release_once(runtime))
    assert (result.decision, result.reason) == (ReleaseDecision.BLOCK, "failed:answer.ok")


def test_revisable_turns_a_failure_into_revise_with_diagnostics() -> None:
    runtime = Runtime.development(
        verifiers=[always_fail], require=["answer.ok"], revisable=["answer.ok"]
    )
    result = asyncio.run(release_once(runtime))
    assert result.decision is ReleaseDecision.REVISE
    assert [d.code for d in result.diagnostics] == ["bad"]


@verifier("answer.ok", verifier_id="never-revisable")
def never_revisable(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    return VerificationResult(Verdict.FAIL, (Diagnostic("bad"),), revisable=False)


def test_a_failure_marked_not_revisable_blocks_on_a_revisable_dimension() -> None:
    runtime = Runtime.development(
        verifiers=[never_revisable], require=["answer.ok"], revisable=["answer.ok"]
    )
    result = asyncio.run(release_once(runtime))
    assert (result.decision, result.reason) == (ReleaseDecision.BLOCK, "failed:answer.ok")


@pytest.mark.parametrize("verdict", [Verdict.PASS, Verdict.UNKNOWN, Verdict.NOT_APPLICABLE])
def test_only_a_failure_can_be_marked_not_revisable(verdict: Verdict) -> None:
    with pytest.raises(ValueError, match="only a FAIL"):
        VerificationResult(verdict, revisable=False)


def test_development_writes_to_the_given_audit_sink(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    runtime = Runtime.development(
        verifiers=[always_fail], require=["answer.ok"], audit=JsonlAuditSink(path)
    )
    asyncio.run(release_once(runtime))
    drawn = span_trace_mermaid(trace_audit_as_spans(path, "run-1"))
    assert "decision=block" in drawn and "enforced" not in drawn


async def complete(content: bytes, operation: Operation) -> bytes:
    return json.dumps({"text": json.loads(content)["question"]}).encode()


def test_development_accepts_routes_beyond_model_action() -> None:
    route = (OperationKind.MODEL_CALL, "answer-model", "complete")
    runtime = Runtime.development(adapters={route: complete})

    async def main() -> Any:
        async with runtime.run("run-1") as ctx:
            return await ctx.invoke(*route, {"question": "hi"})

    assert asyncio.run(main()) == {"text": "hi"}


def test_an_adapter_route_that_a_model_already_uses_is_refused() -> None:
    async def model(request: dict[str, Any]) -> dict[str, Any]:
        return request

    route = (OperationKind.MODEL_CALL, "chat", MODEL_ACTION)
    with pytest.raises(SdkError, match="registered twice"):
        Runtime.development(models={"chat": model}, adapters={route: complete})


def test_unenforced_release_hands_the_value_back_and_keeps_the_judgement() -> None:
    sink = Recorded()
    runtime = Runtime.development(
        verifiers=[always_fail], require=["answer.ok"], enforce=False, audit=sink
    )
    result = asyncio.run(release_once(runtime, {"answer": "x"}))
    assert result.decision is ReleaseDecision.RELEASE
    assert result.unenforced is ReleaseDecision.BLOCK
    assert result.reason == "unenforced:failed:answer.ok"
    assert result.content == b'{"answer":"x"}'
    assert [d.code for d in result.diagnostics] == ["bad"]
    (decided,) = sink.of(AuditEventType.RELEASE_DECIDED)
    assert (decided.decision, decided.reason_code) == ("block", "failed:answer.ok")
    assert decided.attributes["enforced"] == "false"


def test_a_passing_release_is_not_marked_unenforced() -> None:
    sink = Recorded()
    runtime = Runtime.development(enforce=False, audit=sink)
    result = asyncio.run(release_once(runtime))
    assert (result.decision, result.unenforced) == (ReleaseDecision.RELEASE, None)
    (decided,) = sink.of(AuditEventType.RELEASE_DECIDED)
    assert "enforced" not in decided.attributes


def test_unenforced_release_weakens_the_security_report() -> None:
    report = Runtime.development(enforce=False).security_report()
    assert report.state_of(Protection.RELEASE_ENFORCEMENT).status is ProtectionStatus.DISABLED
    assert report.weakened
    enforced = Runtime.development().security_report()
    assert enforced.state_of(Protection.RELEASE_ENFORCEMENT).status is ProtectionStatus.ACTIVE


def test_the_secure_posture_refuses_unenforced_release() -> None:
    with pytest.raises(SecurityConfigurationError, match="allow_unenforced_release"):
        Runtime.local(
            registry=AssuranceRegistry(),
            verifiers=[],
            security=SecurityConfig(allow_unenforced_release=True),
        )


@pytest.mark.parametrize(
    "reason",
    ["failed:d", "unknown:d", "missing_receipt:d", "insufficient_assurance:d", "human_review:d"],
)
def test_verification_shortfalls_may_go_unenforced(reason: str) -> None:
    assert is_shortfall(ReleaseResult(ReleaseDecision.BLOCK, None, reason))


@pytest.mark.parametrize(
    "reason",
    [
        "forged_receipt:d",
        "subject_mismatch:d",
        "invalid_receipt:d:['expired']",
        "policy_changed",
        "audit_unavailable",
        "release_policy_unavailable",
        "unauthenticated:receipt_set",
    ],
)
def test_integrity_failures_stay_enforced(reason: str) -> None:
    assert not is_shortfall(ReleaseResult(ReleaseDecision.BLOCK, None, reason))


def test_the_cli_prints_the_unenforced_decision(capsys: pytest.CaptureFixture[str]) -> None:
    result = ReleaseResult(
        ReleaseDecision.RELEASE,
        b"{}",
        "unenforced:failed:d",
        (Diagnostic("bad"),),
        unenforced=ReleaseDecision.BLOCK,
    )
    print_result(result)
    assert capsys.readouterr().out.splitlines() == [
        "decision: release",
        "reason: unenforced:failed:d",
        "unenforced: block",
        "content: {}",
        "diagnostic: bad",
    ]


def test_trace_marks_an_unenforced_release(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    runtime = Runtime.development(
        verifiers=[always_fail], require=["answer.ok"], enforce=False, audit=JsonlAuditSink(path)
    )
    asyncio.run(release_once(runtime))
    trace = trace_audit_as_spans(path, "run-1")
    assert "decision=block" in span_trace_tree(trace)
    assert "enforced=false" in span_trace_tree(trace)
    assert "enforced=false" in span_trace_mermaid(trace)


def test_the_gate_passes_evidence_to_the_verifier() -> None:
    gate = OutputGate(verifiers=[grounded])
    result = gate.check({"answer": "14 days"}, evidence=[{"text": "within 14 days"}])
    assert result.released
    assert result.value == {"answer": "14 days"}
    assert (result.judged, result.enforced, result.reason) == (ReleaseDecision.RELEASE, True, "ok")


def test_the_gate_blocks_or_revises_an_unsupported_value() -> None:
    blocked = OutputGate(verifiers=[grounded]).check(
        {"answer": "30 days"}, evidence=[{"text": "within 14 days"}]
    )
    assert (blocked.decision, blocked.value) == (ReleaseDecision.BLOCK, None)
    revised = OutputGate(verifiers=[grounded], revisable=[GROUNDED]).check(
        {"answer": "30 days"}, evidence=[{"text": "within 14 days"}]
    )
    assert revised.decision is ReleaseDecision.REVISE
    assert [d.code for d in revised.diagnostics] == ["unsupported"]


def test_the_gate_without_evidence_abstains_instead_of_passing() -> None:
    result = OutputGate(verifiers=[grounded]).check({"answer": "14 days"})
    assert (result.decision, result.reason) == (ReleaseDecision.ABSTAIN, f"unknown:{GROUNDED}")


def test_a_report_only_gate_releases_and_says_what_it_would_have_done() -> None:
    gate = OutputGate(verifiers=[grounded], mode=GateMode.REPORT)
    result = gate.check({"answer": "30 days"}, evidence=[{"text": "within 14 days"}])
    assert (result.decision, result.judged) == (ReleaseDecision.RELEASE, ReleaseDecision.BLOCK)
    assert not result.enforced
    assert result.value == {"answer": "30 days"}
    assert gate.runtime.security_report().weakened


def test_the_gate_records_its_entry_in_the_audit() -> None:
    sink = Recorded()
    OutputGate(verifiers=[grounded], audit=sink).check({"answer": "a"}, run_id="gate-1")
    (started,) = sink.of(AuditEventType.RUN_STARTED)
    (decided,) = sink.of(AuditEventType.RELEASE_DECIDED)
    assert started.attributes["entry"] == "output_gate"
    assert decided.attributes["entry"] == "output_gate"
    assert started.run_id == "gate-1"


def as_json(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def test_normalize_converts_the_value_and_the_evidence_before_the_check() -> None:
    due = date(2026, 1, 14)
    gate = OutputGate(verifiers=[grounded], normalize=as_json)
    result = gate.check({"answer": due}, evidence=[{"text": "due 2026-01-14", "at": due}])
    assert result.released
    assert result.value == {"answer": due}


def test_check_refuses_to_run_inside_an_event_loop() -> None:
    gate = OutputGate(verifiers=[grounded])

    async def main() -> ReleaseDecision:
        with pytest.raises(SdkError, match="await acheck"):
            gate.check({"answer": "a"})
        result = await gate.acheck({"answer": "a"}, evidence=[{"text": "a"}])
        return result.decision

    assert asyncio.run(main()) is ReleaseDecision.RELEASE


def test_threads_can_share_one_gate() -> None:
    gate = OutputGate(verifiers=[grounded])
    decisions: list[ReleaseDecision] = []

    def work(index: int) -> None:
        result = gate.check({"answer": "a"}, evidence=[{"text": "a"}], run_id=f"t{index}")
        decisions.append(result.decision)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert decisions == [ReleaseDecision.RELEASE] * 8


def test_the_gate_requires_a_verifier_for_every_required_dimension() -> None:
    with pytest.raises(SdkError, match="at least one verifier"):
        OutputGate()
    with pytest.raises(SdkError, match="no verifier for answer.other"):
        OutputGate(verifiers=[grounded], require=[GROUNDED, "answer.other"])


def test_a_given_runtime_owns_the_policy() -> None:
    runtime = Runtime.development(verifiers=[grounded], require=[GROUNDED])
    with pytest.raises(SdkError, match="mode, require come from the given runtime"):
        OutputGate(runtime=runtime, require=[GROUNDED], mode=GateMode.REPORT)
    gate = OutputGate(runtime=runtime)
    assert gate.check({"answer": "a"}, evidence=[{"text": "a"}]).released


async def test_a_released_gate_value_is_what_was_checked_not_the_callers_object() -> None:
    import asyncio

    from tystio.agent.sdk import OutputGate, Verdict

    class Slow:
        verifier_id = "slow"
        verifier_version = "1"
        dimension_id = "answer.safe"

        async def verify(self, calls: Any, subject: Any, evidence: Any) -> Verdict:
            await run_ready_tasks()
            return Verdict.PASS

    gate = OutputGate(verifiers=[Slow()])
    value = {"answer": "hello"}
    result = await gate.acheck(value)
    value["answer"] = "changed later"
    assert result.value == {"answer": "hello"}
    assert result.value is not value

    async def change_during_check() -> None:
        value["answer"] = "changed during the check"

    changing = asyncio.create_task(change_during_check())
    during = await gate.acheck(value)
    await changing
    assert during.value == during.release.value


async def test_the_gate_closes_the_runtime_it_built_and_leaves_one_passed_in_open() -> None:
    async with OutputGate(verifiers=[grounded]) as gate:
        result = await gate.acheck({"answer": "14 days"}, evidence=[{"text": "within 14 days"}])
        assert result.released
    assert gate.runtime.closed
    runtime = Runtime.development(verifiers=[grounded], require=[GROUNDED])
    async with OutputGate(runtime=runtime) as borrowed:
        assert borrowed.runtime is runtime
    assert not runtime.closed
    await runtime.aclose()


def test_a_synchronous_gate_closes_its_runtime_with_close() -> None:
    gate = OutputGate(verifiers=[grounded])
    for _ in range(2):
        assert gate.check({"answer": "a"}, evidence=[{"text": "a"}]).released
    gate.close()
    assert gate.runtime.closed
