import asyncio
import gc
import json
import warnings
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.core.digest import Snapshot, digest_of_bytes, snapshot_of
from motif.agent.core.kernel import Operation, OperationKind
from motif.agent.core.receipt import (
    Receipt,
    ReceiptAuthority,
    ReceiptState,
    Verdict,
    VerificationMethod,
    signed_receipt_bytes,
)
from motif.agent.core.release import (
    ReleaseDecision,
    ReleaseGate,
    ReleasePolicy,
    Requirement,
)
from motif.agent.core.signing import HmacVerifier
from motif.agent.sdk import (
    MODEL_ACTION,
    OutputGate,
    Runtime,
    SdkError,
    SdkWarning,
    VerificationCalls,
    VerificationResult,
    verifier,
)
from motif.agent.sdk.authoring import HmacSigner
from motif.agent.sdk.limits import RuntimeLimits
from motif.agent.sdk.parallel import run_bounded

JUDGE = "judge-model"
JUDGE_ROUTE = (OperationKind.MODEL_CALL, JUDGE, MODEL_ACTION)


class Judge:
    def __init__(self, verdicts: dict[int, Any] | None = None) -> None:
        self.verdicts = verdicts or {}
        self.in_flight = 0
        self.peak = 0
        self.calls: list[int] = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        check = json.loads(content)["check"]
        self.calls.append(check)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            await asyncio.sleep(0)
            await self.gate.wait()
        finally:
            self.in_flight -= 1
        outcome = self.verdicts.get(check, "pass")
        if isinstance(outcome, BaseException):
            raise outcome
        return json.dumps({"verdict": outcome}).encode()


def judged(index: int) -> Any:
    async def judge(
        calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> Verdict:
        reply = await calls.invoke(JUDGE, MODEL_ACTION, {"check": index})
        return Verdict(reply["verdict"])

    judge.__name__ = f"judge_{index}"
    return verifier(f"bench.judge_{index}", verifier_id=f"judge-{index}", mediated=True)(judge)


def rule(index: int, order: list[str], verdict: Verdict = Verdict.PASS) -> Any:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        order.append(f"rule-{index}")
        return VerificationResult(verdict)

    check.__name__ = f"rule_{index}"
    return verifier(f"bench.rule_{index}", verifier_id=f"rule-{index}", mediated=False)(check)


class Events:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)


def runtime_with(
    verifiers: Sequence[Any],
    judge: Judge,
    *,
    limit: int | None = None,
    audit: Any = None,
) -> Runtime:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        runtime = Runtime.development(
            verifiers=verifiers,
            require=[v.dimension_id for v in verifiers],
            adapters={JUDGE_ROUTE: judge},
            audit=audit,
        )
    if limit is not None:
        runtime.max_parallel_verifications = limit
    return runtime


async def test_independent_model_verifiers_overlap_and_each_issues_its_receipt() -> None:
    judge = Judge()
    runtime = runtime_with([judged(i) for i in range(4)], judge)
    async with runtime.run("r") as ctx:
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.RELEASE
    assert judge.peak == 4
    assert sorted(judge.calls) == [0, 1, 2, 3]


async def test_the_parallel_limit_bounds_model_verifiers_in_flight() -> None:
    judge = Judge()
    runtime = runtime_with([judged(i) for i in range(5)], judge, limit=2)
    async with runtime.run("r") as ctx:
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.RELEASE
    assert judge.peak == 2
    assert sorted(judge.calls) == [0, 1, 2, 3, 4]


async def test_a_limit_of_one_runs_verifiers_one_after_another() -> None:
    judge = Judge()
    runtime = runtime_with([judged(i) for i in range(3)], judge, limit=1)
    async with runtime.run("r") as ctx:
        assert (await ctx.release({"answer": 1})).decision is ReleaseDecision.RELEASE
    assert judge.peak == 1


def test_the_parallel_limit_must_be_positive() -> None:
    with pytest.raises(SdkError, match="max_parallel_verifications"):
        RuntimeLimits(max_parallel_verifications=0)


async def test_rule_verifiers_finish_in_order_before_any_model_call_waits() -> None:
    order: list[str] = []
    judge = Judge()
    judge.gate.clear()
    verifiers = [rule(0, order), judged(0), rule(1, order), rule(2, order)]
    runtime = runtime_with(verifiers, judge)
    async with runtime.run("r") as ctx:
        release = asyncio.create_task(ctx.release({"answer": 1}))
        while judge.in_flight == 0:
            await asyncio.sleep(0)
        assert order == ["rule-0", "rule-1", "rule-2"]
        judge.gate.set()
        assert (await release).decision is ReleaseDecision.RELEASE


async def test_a_cheap_pass_does_not_hide_an_expensive_failure() -> None:
    order: list[str] = []
    judge = Judge({1: "fail"})
    runtime = runtime_with([rule(0, order), judged(0), judged(1)], judge)
    async with runtime.run("r") as ctx:
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == "failed:bench.judge_1"
    assert sorted(judge.calls) == [0, 1]


async def test_a_failed_rule_still_runs_every_required_model_verifier() -> None:
    order: list[str] = []
    judge = Judge()
    events = Events()
    verifiers = [rule(0, order, Verdict.FAIL), judged(0), judged(1)]
    runtime = runtime_with(verifiers, judge, audit=events)
    async with runtime.run("r") as ctx:
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.BLOCK
    assert sorted(judge.calls) == [0, 1]
    completed = [e for e in events.events if e.event_type is AuditEventType.VERIFICATION_COMPLETED]
    assert sorted(e.target or "" for e in completed) == [
        "bench.judge_0",
        "bench.judge_1",
        "bench.rule_0",
    ]


@pytest.mark.parametrize("failure", [TimeoutError("slow"), RuntimeError("down")])
async def test_a_provider_failure_or_timeout_is_unknown_and_never_released(
    failure: BaseException,
) -> None:
    judge = Judge({1: failure})
    runtime = runtime_with([judged(0), judged(1), judged(2)], judge)
    async with runtime.run("r") as ctx:
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.ABSTAIN
    assert result.reason == "unknown:bench.judge_1"


async def test_cancelling_a_release_cancels_its_verifiers_and_releases_nothing() -> None:
    judge = Judge()
    judge.gate.clear()
    runtime = runtime_with([judged(i) for i in range(3)], judge)
    async with runtime.run("r") as ctx:
        release = asyncio.create_task(ctx.release({"answer": 1}))
        while judge.in_flight < 3:
            await asyncio.sleep(0)
        release.cancel()
        with pytest.raises(asyncio.CancelledError):
            await release
        assert judge.in_flight == 0
        judge.gate.set()
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.RELEASE
    assert sorted(judge.calls) == [0, 0, 1, 1, 2, 2]


class FailingAfter:
    def __init__(self, allowed: int) -> None:
        self.allowed = allowed

    def append(self, event: AuditEvent) -> None:
        if event.event_type is AuditEventType.VERIFICATION_COMPLETED:
            if self.allowed == 0:
                raise OSError("disk full")
            self.allowed -= 1


async def test_an_audit_failure_during_parallel_verification_blocks_the_release() -> None:
    judge = Judge()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        verifiers = [judged(i) for i in range(3)]
        runtime = Runtime.development(
            verifiers=verifiers,
            require=[v.dimension_id for v in verifiers],
            adapters={JUDGE_ROUTE: judge},
            audit=FailingAfter(1),
        )
    runtime.audit._fail_closed = True
    async with runtime.run("r") as ctx:
        result = await ctx.release({"answer": 1})
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == "audit_unavailable"


async def test_the_same_value_is_not_verified_twice_but_a_changed_value_is() -> None:
    judge = Judge()
    runtime = runtime_with([judged(0), judged(1)], judge)
    async with runtime.run("r") as ctx:
        await ctx.release({"answer": 1})
        await ctx.release({"answer": 1})
        assert sorted(judge.calls) == [0, 1]
        await ctx.release({"answer": 2})
    assert sorted(judge.calls) == [0, 0, 1, 1]


async def test_explicit_verification_runs_again_when_asked() -> None:
    judge = Judge()
    runtime = runtime_with([judged(0), judged(1)], judge)
    async with runtime.run("r") as ctx:
        assert await ctx.verify("bench.judge_0", {"answer": 1}) is Verdict.PASS
        assert await ctx.verify("bench.judge_0", {"answer": 1}) is Verdict.PASS
    assert judge.calls == [0, 0]


async def test_run_bounded_raises_the_first_failure_and_cancels_the_rest() -> None:
    cancelled: list[int] = []
    started = asyncio.Event()

    async def slow() -> int:
        started.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.append(1)
            raise
        return 1

    async def broken() -> int:
        await started.wait()
        raise ValueError("bad")

    with pytest.raises(ValueError, match="bad"):
        await run_bounded([slow, broken], 4)
    assert cancelled == [1]


async def test_run_bounded_reports_every_failure_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def broken(name: str) -> int:
        await asyncio.sleep(0)
        raise ValueError(name)

    with pytest.raises(ValueError, match="first") as raised:
        await run_bounded([lambda: broken("first"), lambda: broken("second")], 4)
    assert any("second" in note for note in raised.value.__notes__)
    gc.collect()
    await asyncio.sleep(0)
    assert "never retrieved" not in caplog.text


async def test_run_bounded_keeps_call_order_in_its_results() -> None:
    async def after(delay: int) -> int:
        for _ in range(delay):
            await asyncio.sleep(0)
        return delay

    assert await run_bounded([lambda: after(3), lambda: after(0), lambda: after(1)], 2) == [
        3,
        0,
        1,
    ]


async def test_run_bounded_stops_starting_calls_after_an_immediate_failure() -> None:
    started: list[int] = []

    async def first() -> int:
        started.append(0)
        raise KeyError("now")

    async def second() -> int:
        started.append(1)
        return 1

    with pytest.raises(KeyError):
        await run_bounded([first, second], 4)
    assert started == [0]


START = datetime(2026, 1, 1, tzinfo=UTC)
KEY = b"k" * 32


def signed(**changes: Any) -> Receipt:
    unsigned = Receipt(
        subject_digest="s" * 64,
        context_digest="",
        verifier_id="v",
        verifier_version="1",
        dimension_id="core.a",
        verdict=Verdict.PASS,
        issuer_id="issuer",
        policy_version="p",
        issued_at=START,
        expires_at=START + timedelta(minutes=5),
        tag="",
    )
    receipt = replace(unsigned, **changes)
    return replace(receipt, tag=HmacSigner(KEY).sign(signed_receipt_bytes(receipt)))


class CountingVerifier(HmacVerifier):
    def __init__(self) -> None:
        super().__init__(KEY)
        self.checks = 0

    def verify(self, payload: bytes, tag: str) -> bool:
        self.checks += 1
        return super().verify(payload, tag)


def authority(verifier: Any = None) -> ReceiptAuthority:
    return ReceiptAuthority(
        issuer_id="issuer",
        verifier=verifier or HmacVerifier(KEY),
        clock=lambda: START,
        qualified=frozenset({("v", "1", "core.a")}),
        policy_version="p",
    )


def test_a_receipt_is_authenticated_once_and_then_recognised() -> None:
    counting = CountingVerifier()
    checker = authority(counting)
    receipt = signed()
    for _ in range(5):
        assert checker.state_of(receipt) is ReceiptState.VALID
    assert checker.state_of(replace(receipt)) is ReceiptState.VALID
    assert counting.checks == 1


@pytest.mark.parametrize(
    "change",
    [
        {"verdict": Verdict.FAIL},
        {"subject_digest": "t" * 64},
        {"context_digest": "c"},
        {"verifier_version": "2"},
        {"expires_at": START + timedelta(days=1)},
        {"independent_of_generator": True},
        {"method": VerificationMethod.DETERMINISTIC},
    ],
)
def test_a_change_to_an_authenticated_receipt_is_still_forged(change: dict[str, Any]) -> None:
    checker = authority()
    receipt = signed()
    assert checker.state_of(receipt) is ReceiptState.VALID
    assert checker.state_of(replace(receipt, **change)) is ReceiptState.FORGED


def test_an_equal_but_differently_typed_copy_is_checked_in_full() -> None:
    counting = CountingVerifier()
    checker = authority(counting)
    receipt = signed()
    assert checker.state_of(receipt) is ReceiptState.VALID
    as_text = replace(receipt, verdict="pass")  # type: ignore[arg-type]
    shifted = replace(receipt, issued_at=START.astimezone(timezone(timedelta(hours=9))))
    as_number = replace(receipt, independent_of_generator=0)  # type: ignore[arg-type]
    assert as_text == receipt and shifted == receipt and as_number == receipt
    assert checker.state_of(as_text) is ReceiptState.FORGED
    assert checker.state_of(as_number) is ReceiptState.FORGED
    assert checker.state_of(shifted) is ReceiptState.FORGED
    assert counting.checks == 2


def test_a_forged_copy_equal_to_a_genuine_receipt_is_still_found_by_the_gate() -> None:
    candidate = Snapshot(b"{}", digest_of_bytes(b"{}"))
    gate = ReleaseGate(authority())
    genuine = signed(subject_digest=candidate.digest)
    forged = replace(genuine, verdict="pass")  # type: ignore[arg-type]
    assert forged == genuine
    result = gate.release(candidate, [genuine, forged], ReleasePolicy(frozenset({"core.a"})))
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == "forged_receipt:core.a"


def test_a_stronger_requirement_is_not_met_by_a_reused_weaker_receipt() -> None:
    candidate = snapshot_of({"answer": 1})
    genuine = signed(subject_digest=candidate.digest)
    gate = ReleaseGate(authority())
    weak = ReleasePolicy(frozenset({"core.a"}))
    strong = ReleasePolicy(
        requirements=frozenset({Requirement("core.a", require_independent=True)})
    )
    assert gate.release(candidate, [genuine], weak).decision is ReleaseDecision.RELEASE
    stronger = gate.release(candidate, [genuine], strong)
    assert stronger.decision is ReleaseDecision.ABSTAIN
    assert stronger.reason == "insufficient_assurance:core.a"


def test_snapshot_of_keeps_the_digest_of_its_content() -> None:
    value = {"b": [1, 2], "a": "x" * 10_000}
    snapshot = snapshot_of(value)
    assert snapshot.digest == digest_of_bytes(snapshot.content)
    assert snapshot == Snapshot(snapshot.content, snapshot.digest)
    assert snapshot.value == value


async def test_an_output_gate_checks_its_dimensions_together_with_the_evidence() -> None:
    seen: list[tuple[str, int]] = []
    in_flight = [0, 0]

    def awaiting(name: str) -> Any:
        async def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
            in_flight[0] += 1
            in_flight[1] = max(in_flight[1], in_flight[0])
            await asyncio.sleep(0.01)
            in_flight[0] -= 1
            seen.append((name, len(evidence)))
            return VerificationResult(Verdict.PASS if evidence else Verdict.UNKNOWN)

        check.__name__ = name
        return verifier(f"gate.{name}", verifier_id=name, mediated=False)(check)

    gate = OutputGate(verifiers=[awaiting("a"), awaiting("b"), awaiting("c")])
    result = await gate.acheck({"answer": 1}, evidence=[{"doc": 1}])
    assert result.decision is ReleaseDecision.RELEASE
    assert in_flight[1] == 3
    assert sorted(seen) == [("a", 1), ("b", 1), ("c", 1)]
