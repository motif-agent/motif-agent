import json
import warnings
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tystio.agent._internal.runtime.receipts import ReceiptAuthority
from tystio.agent._internal.runtime.release import ReleaseGate
from tystio.agent._internal.runtime.runs.run_identity import OpenRuns
from tystio.agent.kernel.digest import Snapshot, snapshot_of
from tystio.agent.kernel.evidence import EvidenceStatus
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.kernel.receipts import (
    EMPTY_CONTEXT,
    Receipt,
    ReceiptState,
    Verdict,
    context_digest_of,
    signed_receipt_bytes,
)
from tystio.agent.kernel.release import ReleaseDecision, ReleasePolicy, ReleaseResult, Requirement
from tystio.agent.kernel.signing import HmacVerifier
from tystio.agent.ports.verification import VerificationCalls
from tystio.agent.sdk import (
    Context,
    OutputGate,
    Runtime,
    SdkError,
    SdkWarning,
    SecurityConfig,
    VerificationResult,
    agent,
    verifier,
)
from tystio.agent.sdk.execution.development import declared_registry
from tystio.agent.sdk.security.signing import HmacSigner

GROUNDED = "answer.grounded"
FORMAT = "answer.format"
CLAIM = {"claim": "refunds within 14 days"}
SUPPORTS = {"text": "refunds within 14 days of purchase"}
OTHER_SUPPORT = {"text": "we offer refunds within 14 days"}
CONTRADICTS = {"text": "refunds are no longer offered"}
UNRELATED = {"text": "shipping takes two days"}


class Seen:
    def __init__(self) -> None:
        self.grounded: list[list[str]] = []
        self.format: list[int] = []


def grounded_check(seen: Seen) -> Any:
    @verifier(GROUNDED, verifier_id="grounded", needs_evidence=True, mediated=False)
    def grounded(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        seen.grounded.append([json.loads(item.content)["text"] for item in evidence])
        claim = json.loads(subject.content)["claim"]
        texts = [json.loads(item.content)["text"] for item in evidence]
        if any("no longer" in text for text in texts):
            return VerificationResult(Verdict.FAIL)
        supported = any(claim in text or "within 14 days" in text for text in texts)
        return VerificationResult(Verdict.PASS if supported else Verdict.FAIL)

    return grounded


def format_check(seen: Seen) -> Any:
    @verifier(FORMAT, verifier_id="format", mediated=False, uses_evidence=False)
    def well_formed(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        seen.format.append(len(evidence))
        return VerificationResult(Verdict.PASS)

    return well_formed


def runtime_of(seen: Seen, *, blind: bool = True, agents: Sequence[Any] = ()) -> Runtime:
    verifiers = [grounded_check(seen)]
    if blind:
        verifiers.append(format_check(seen))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.development(
            verifiers=verifiers,
            require=[v.dimension_id for v in verifiers],
            agents=agents,
        )


async def test_a_release_with_changed_evidence_is_checked_against_that_evidence() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        assert await ctx.verify(GROUNDED, CLAIM, [SUPPORTS]) is Verdict.PASS
        result = await ctx.release(CLAIM, evidence=[CONTRADICTS])
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == f"failed:{GROUNDED}"
    assert seen.grounded == [[SUPPORTS["text"]], [CONTRADICTS["text"]]]


async def test_a_release_with_other_supporting_evidence_is_verified_again() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, [SUPPORTS])
        result = await ctx.release(CLAIM, evidence=[OTHER_SUPPORT])
    assert result.decision is ReleaseDecision.RELEASE
    assert seen.grounded == [[SUPPORTS["text"]], [OTHER_SUPPORT["text"]]]


async def test_the_same_evidence_reuses_the_receipt() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, [SUPPORTS, UNRELATED])
        result = await ctx.release(CLAIM, evidence=[SUPPORTS, UNRELATED])
    assert result.decision is ReleaseDecision.RELEASE
    assert len(seen.grounded) == 1


@pytest.mark.parametrize(
    ("verified", "released"),
    [
        ([SUPPORTS, UNRELATED], [UNRELATED, SUPPORTS]),
        ([SUPPORTS, UNRELATED], [SUPPORTS]),
        ([SUPPORTS], [SUPPORTS, UNRELATED]),
        ([SUPPORTS], [SUPPORTS, SUPPORTS]),
    ],
    ids=["reordered", "removed", "added", "duplicated"],
)
async def test_any_change_to_the_evidence_list_is_verified_again(
    verified: list[dict[str, str]], released: list[dict[str, str]]
) -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, verified)
        result = await ctx.release(CLAIM, evidence=released)
    assert result.decision is ReleaseDecision.RELEASE
    assert seen.grounded[-1] == [item["text"] for item in released]
    assert len(seen.grounded) == 2


async def test_added_contradicting_evidence_blocks_a_previously_passed_value() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, [SUPPORTS])
        result = await ctx.release(CLAIM, evidence=[SUPPORTS, CONTRADICTS])
    assert result.decision is ReleaseDecision.BLOCK


async def test_a_release_without_evidence_is_judged_on_every_receipt_for_the_value() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, [SUPPORTS])
        assert (await ctx.release(CLAIM)).decision is ReleaseDecision.RELEASE
        await ctx.verify(GROUNDED, CLAIM, [CONTRADICTS])
        result = await ctx.release(CLAIM)
    assert result.decision is ReleaseDecision.BLOCK
    assert len(seen.grounded) == 2


async def test_a_failure_against_earlier_evidence_still_withholds_the_value() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, [CONTRADICTS])
        result = await ctx.release(CLAIM, evidence=[SUPPORTS])
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == f"failed:{GROUNDED}"


async def test_explicit_verification_runs_again_with_the_same_evidence() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        await ctx.verify(GROUNDED, CLAIM, [SUPPORTS])
        await ctx.verify(GROUNDED, CLAIM, [SUPPORTS])
        result = await ctx.release(CLAIM, evidence=[SUPPORTS])
    assert result.decision is ReleaseDecision.RELEASE
    assert len(seen.grounded) == 2


async def test_an_evidence_blind_verifier_never_sees_evidence_and_is_not_rerun() -> None:
    seen = Seen()
    runtime = runtime_of(seen)
    async with runtime.run("r") as ctx:
        assert await ctx.verify(FORMAT, CLAIM, [SUPPORTS]) is Verdict.PASS
        await ctx.release(CLAIM, evidence=[SUPPORTS])
        result = await ctx.release(CLAIM, evidence=[OTHER_SUPPORT])
    assert result.decision is ReleaseDecision.RELEASE
    assert seen.format == [0]
    assert len(seen.grounded) == 2


async def test_a_verifier_without_a_declaration_is_treated_as_using_evidence() -> None:
    calls: list[int] = []

    class Plain:
        verifier_id = "plain"
        verifier_version = "1"
        dimension_id = FORMAT

        async def verify(
            self, calls_: VerificationCalls, subject: Snapshot, evidence: tuple[Snapshot, ...]
        ) -> Verdict:
            calls.append(len(evidence))
            return Verdict.PASS

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        runtime = Runtime.development(verifiers=[Plain()], require=[FORMAT])
    async with runtime.run("r") as ctx:
        await ctx.release(CLAIM, evidence=[SUPPORTS])
        await ctx.release(CLAIM, evidence=[OTHER_SUPPORT])
    assert calls == [1, 1]


def test_needing_evidence_and_declaring_it_unused_is_refused() -> None:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> Verdict:
        return Verdict.PASS

    with pytest.raises(SdkError, match="uses_evidence"):
        verifier(GROUNDED, needs_evidence=True, uses_evidence=False, mediated=False)(check)


async def test_an_output_gate_binds_its_release_to_the_evidence() -> None:
    seen = Seen()
    gate = OutputGate(verifiers=[grounded_check(seen), format_check(seen)])
    passed = await gate.acheck(CLAIM, evidence=[SUPPORTS])
    blocked = await gate.acheck(CLAIM, evidence=[CONTRADICTS])
    assert passed.decision is ReleaseDecision.RELEASE
    assert blocked.decision is ReleaseDecision.BLOCK
    assert len(seen.grounded) == 2
    assert seen.format == [0, 0]


@agent(requires=[GROUNDED])
async def child(ctx: Context, evidence: list[dict[str, str]]) -> ReleaseResult:
    return await ctx.release(CLAIM, evidence=evidence)


@agent(requires=[GROUNDED])
async def parent_same(ctx: Context) -> ReleaseResult:
    await child(ctx, [SUPPORTS])
    return await ctx.release(CLAIM, evidence=[SUPPORTS])


@agent(requires=[GROUNDED])
async def parent_changed(ctx: Context) -> ReleaseResult:
    await child(ctx, [SUPPORTS])
    return await ctx.release(CLAIM, evidence=[CONTRADICTS])


@agent(requires=[GROUNDED])
async def parent_undeclared(ctx: Context) -> ReleaseResult:
    await child(ctx, [SUPPORTS])
    return await ctx.release(CLAIM)


def nested_runtime(seen: Seen) -> Runtime:
    agents: list[Any] = [child, parent_same, parent_changed, parent_undeclared]
    verifiers = [grounded_check(seen)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.local(
            registry=declared_registry(agents, verifiers),
            verifiers=verifiers,
            policy_layers=[PolicyLayer("development")],
            security=SecurityConfig.development(),
            agents=agents,
            policy_scope="agent",
        )


async def test_a_parent_reuses_a_child_receipt_only_for_the_same_evidence() -> None:
    seen = Seen()
    runtime = nested_runtime(seen)
    async with runtime.run("same") as ctx:
        same = await parent_same(ctx)
    assert same.decision is ReleaseDecision.RELEASE
    assert len(seen.grounded) == 1
    async with runtime.run("changed") as ctx:
        changed = await parent_changed(ctx)
    assert changed.decision is ReleaseDecision.BLOCK
    assert seen.grounded[-1] == [CONTRADICTS["text"]]


async def test_a_parent_without_evidence_does_not_inherit_an_evidence_bound_receipt() -> None:
    seen = Seen()
    runtime = nested_runtime(seen)
    async with runtime.run("r") as ctx:
        result = await parent_undeclared(ctx)
    assert result.decision is ReleaseDecision.ABSTAIN
    assert result.reason == f"unknown:{GROUNDED}"
    assert seen.grounded == [[SUPPORTS["text"]]]


START = datetime(2026, 1, 1, tzinfo=UTC)
KEY = b"k" * 32
SUBJECT = snapshot_of(CLAIM)
CONTEXT_A = context_digest_of([snapshot_of(SUPPORTS)])
CONTEXT_B = context_digest_of([snapshot_of(OTHER_SUPPORT)])


def signed(**changes: Any) -> Receipt:
    unsigned = Receipt(
        subject_digest=SUBJECT.digest,
        context_digest=CONTEXT_A,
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


def authority(**options: Any) -> ReceiptAuthority:
    defaults: dict[str, Any] = {
        "issuer_id": "issuer",
        "verifier": HmacVerifier(KEY),
        "clock": lambda: START,
        "qualified": frozenset({("v", "1", "core.a")}),
        "policy_version": "p",
        "open_runs": OpenRuns(),
    }
    return ReceiptAuthority(**{**defaults, **options})


POLICY = ReleasePolicy(frozenset({"core.a"}))


def test_the_gate_withholds_a_pass_bound_to_other_evidence() -> None:
    gate = ReleaseGate(authority())
    receipt = signed()
    assert gate.release(SUBJECT, [receipt], POLICY).decision is ReleaseDecision.RELEASE
    same = gate.release(SUBJECT, [receipt], POLICY, context_digest=CONTEXT_A)
    other = gate.release(SUBJECT, [receipt], POLICY, context_digest=CONTEXT_B)
    assert same.decision is ReleaseDecision.RELEASE
    assert other.decision is ReleaseDecision.ABSTAIN
    assert other.reason == "evidence_mismatch:core.a"


def test_only_a_registered_evidence_blind_verifier_with_no_evidence_crosses_evidence() -> None:
    blind = authority(evidence_blind=frozenset({("v", "1", "core.a")}))
    without = signed(context_digest=EMPTY_CONTEXT)
    with_evidence = signed()
    gate = ReleaseGate(blind)
    released = gate.release(SUBJECT, [without], POLICY, context_digest=CONTEXT_B)
    assert released.decision is ReleaseDecision.RELEASE
    mismatched = gate.release(SUBJECT, [with_evidence], POLICY, context_digest=CONTEXT_B)
    assert mismatched.reason == "evidence_mismatch:core.a"
    unregistered = ReleaseGate(authority())
    refused = unregistered.release(SUBJECT, [without], POLICY, context_digest=CONTEXT_B)
    assert refused.reason == "evidence_mismatch:core.a"


def test_a_stronger_requirement_is_still_applied_to_evidence_bound_receipts() -> None:
    gate = ReleaseGate(authority())
    strong = ReleasePolicy(
        requirements=frozenset({Requirement("core.a", require_independent=True)})
    )
    result = gate.release(SUBJECT, [signed()], strong, context_digest=CONTEXT_A)
    assert result.reason == "insufficient_assurance:core.a"


def test_a_receipt_from_an_earlier_policy_is_not_valid() -> None:
    gate = ReleaseGate(authority(policy_version="p2"))
    result = gate.release(SUBJECT, [signed()], POLICY, context_digest=CONTEXT_A)
    assert result.decision is ReleaseDecision.ABSTAIN
    assert "policy_mismatch" in result.reason


class StaleEvidence:
    def __init__(self) -> None:
        self.stale: set[str] = set()

    def status_of(self, digest: str) -> EvidenceStatus:
        return EvidenceStatus.STALE if digest in self.stale else EvidenceStatus.FRESH


def test_evidence_that_went_stale_outside_the_run_invalidates_the_receipt() -> None:
    view = StaleEvidence()
    checker = authority(evidence_view=view)
    receipt = signed()
    supports = snapshot_of(SUPPORTS).digest
    checker.record_issued(receipt, (supports,), None)
    gate = ReleaseGate(checker)
    assert gate.release(SUBJECT, [receipt], POLICY).decision is ReleaseDecision.RELEASE
    view.stale.add(supports)
    assert checker.state_of(receipt) is ReceiptState.EVIDENCE_INVALID
    assert gate.release(SUBJECT, [receipt], POLICY).decision is ReleaseDecision.ABSTAIN


def test_the_context_digest_keeps_evidence_order() -> None:
    first, second = snapshot_of(SUPPORTS), snapshot_of(UNRELATED)
    assert context_digest_of([first, second]) != context_digest_of([second, first])
    assert context_digest_of([first]) != context_digest_of([first, first])
    assert context_digest_of(()) == EMPTY_CONTEXT
