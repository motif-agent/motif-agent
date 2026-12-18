from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from motif.agent.core.assurance.receipt import Diagnostic, Verdict, VerificationMethod
from motif.agent.core.digest import Snapshot, digest_of_bytes, snapshot_of
from motif.agent.core.mediation.authorization import (
    ApprovalLedger,
    ApprovalRequirement,
    ApprovalRequirements,
    Decision,
    grant_payload,
)
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.ext.trust.asymmetric import Ed25519Signer, Ed25519Verifier, generate_private_key
from motif.agent.ext.trust.human_review import (
    EVIDENCE_KEY,
    REVIEW_ACTION,
    HumanReviewVerifier,
    review_evidence,
    review_route,
)

T0 = datetime(2026, 3, 1, tzinfo=UTC)
REQUESTER = PrincipalRef("user", "alice")
REVIEWER = PrincipalRef("user", "bob")
PRINCIPAL = PrincipalContext(REQUESTER, REQUESTER, REQUESTER, "tenant-a")


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class NoCalls:
    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError("human review must not call out")

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError("human review must not look up")


class CallsAs(NoCalls):
    def __init__(self, principal: PrincipalContext) -> None:
        self.principal = principal


class Harness:
    def __init__(self) -> None:
        key = generate_private_key()
        self.signer = Ed25519Signer("reviewers", key)
        self.clock = Clock()
        requirement = ApprovalRequirement(frozenset({REVIEWER}), timedelta(hours=1))
        self.ledger = ApprovalLedger(
            verifier=Ed25519Verifier("reviewers", key.public_key()),
            clock=self.clock,
            policy_version="p1",
            requirements=ApprovalRequirements({review_route("tone"): requirement}),
        )
        self.verifier = HumanReviewVerifier(self.ledger, "tone", "the reply is polite")

    def approve(self, value: Any, principal: PrincipalContext = PRINCIPAL) -> str:
        request = self.verifier.request_review(principal, value)
        template = self.ledger.decide(request, REVIEWER, Decision.APPROVED)
        assert template is not None
        unsigned = replace(template, issuer_id="reviewers")
        self.ledger.accept_grant(replace(unsigned, tag=self.signer.sign(grant_payload(unsigned))))
        return request.request_id

    async def verify(
        self, value: Any, *evidence: Snapshot, caller: PrincipalContext = PRINCIPAL
    ) -> tuple[Verdict, tuple[str, ...]]:
        result = await self.verifier.verify(CallsAs(caller), snapshot_of(value), evidence)
        return result.verdict, tuple(d.code for d in result.diagnostics)


def evidence_for(request_id: str, principal: PrincipalContext = PRINCIPAL) -> Snapshot:
    return snapshot_of(review_evidence(request_id, principal))


def _raw(content: bytes) -> Snapshot:
    return Snapshot(content, digest_of_bytes(content))


def test_route_evidence_and_identity() -> None:
    assert review_route("tone") == (OperationKind.RELEASE, "tone", REVIEW_ACTION)
    assert review_evidence("r1", PRINCIPAL) == {
        EVIDENCE_KEY: {"request_id": "r1", "requester": ["user", "alice"], "tenant_id": "tenant-a"}
    }
    harness = Harness()
    verifier = harness.verifier
    assert (verifier.dimension_id, verifier.claim) == ("tone", "the reply is polite")
    assert verifier.method is VerificationMethod.HUMAN
    assert verifier.independent_of_generator is True
    first = verifier.target_of("sha256:abc")
    assert first == verifier.target_of("sha256:abc")
    assert first != verifier.target_of("sha256:abd")
    other_claim = HumanReviewVerifier(harness.ledger, "tone", "the reply is short")
    assert other_claim.target_of("sha256:abc") != first


def test_construction_refuses_empty_claim_and_unrequired_dimension() -> None:
    harness = Harness()
    with pytest.raises(ValueError, match="claim: must be a non-empty string"):
        HumanReviewVerifier(harness.ledger, "tone", "   ")
    with pytest.raises(ValueError, match="no reviewer requirement for 'facts'"):
        HumanReviewVerifier(harness.ledger, "facts", "true")


def test_request_review_binds_route_requester_tenant_and_value_digest() -> None:
    harness = Harness()
    request = harness.verifier.request_review(PRINCIPAL, {"text": "hi"})
    assert request.route == review_route("tone")
    assert request.requester == REQUESTER
    assert request.tenant_id == "tenant-a"
    assert request.payload_digest == harness.verifier.target_of(snapshot_of({"text": "hi"}).digest)


async def test_an_approved_review_passes_once() -> None:
    harness = Harness()
    request_id = harness.approve({"text": "hi"})
    assert await harness.verify({"text": "hi"}, evidence_for(request_id)) == (Verdict.PASS, ())
    assert await harness.verify({"text": "hi"}, evidence_for(request_id)) == (
        Verdict.UNKNOWN,
        ("approval_consumed",),
    )


async def test_approval_does_not_transfer_to_a_different_subject() -> None:
    harness = Harness()
    request_id = harness.approve({"text": "hi"})
    assert await harness.verify({"text": "bye"}, evidence_for(request_id)) == (
        Verdict.UNKNOWN,
        ("approval_missing",),
    )
    assert await harness.verify({"text": "hi"}, evidence_for(request_id)) == (Verdict.PASS, ())


async def test_approval_is_bound_to_requester_and_tenant() -> None:
    harness = Harness()
    request_id = harness.approve("v")
    mallory = PrincipalContext(
        PrincipalRef("user", "mallory"),
        PrincipalRef("user", "mallory"),
        PrincipalRef("user", "mallory"),
        "tenant-a",
    )
    assert await harness.verify("v", evidence_for(request_id, mallory), caller=mallory) == (
        Verdict.UNKNOWN,
        ("approval_requester_mismatch",),
    )
    other_tenant = replace(PRINCIPAL, tenant_id="tenant-b")
    assert await harness.verify(
        "v", evidence_for(request_id, other_tenant), caller=other_tenant
    ) == (
        Verdict.UNKNOWN,
        ("approval_tenant_mismatch",),
    )
    assert await harness.verify("v", evidence_for(request_id)) == (Verdict.PASS, ())


async def test_expired_approval_is_undecided() -> None:
    harness = Harness()
    request_id = harness.approve("v")
    harness.clock.now = T0 + timedelta(hours=2)
    assert await harness.verify("v", evidence_for(request_id)) == (
        Verdict.UNKNOWN,
        ("approval_expired",),
    )


async def test_rejected_and_pending_reviews() -> None:
    harness = Harness()
    request = harness.verifier.request_review(PRINCIPAL, "v")
    assert await harness.verify("v", evidence_for(request.request_id)) == (
        Verdict.UNKNOWN,
        ("human_review_pending",),
    )
    assert harness.ledger.decide(request, REVIEWER, Decision.REJECTED) is None
    result = await harness.verifier.verify(
        CallsAs(PRINCIPAL), snapshot_of("v"), (evidence_for(request.request_id),)
    )
    assert result.verdict is Verdict.FAIL
    assert result.diagnostics == (Diagnostic("human_review_rejected", "tone"),)


async def test_approved_without_an_accepted_grant_is_missing() -> None:
    harness = Harness()
    request = harness.verifier.request_review(PRINCIPAL, "v")
    harness.ledger.decide(request, REVIEWER, Decision.APPROVED)
    assert await harness.verify("v", evidence_for(request.request_id)) == (
        Verdict.UNKNOWN,
        ("approval_missing",),
    )


async def test_missing_ambiguous_and_unrelated_evidence() -> None:
    harness = Harness()
    unrelated = (snapshot_of({"other": 1}), snapshot_of([1, 2]), _raw(b"not json"))
    assert await harness.verify("v", *unrelated) == (Verdict.UNKNOWN, ("human_review_missing",))
    assert await harness.verify("v") == (Verdict.UNKNOWN, ("human_review_missing",))
    first = harness.approve("v")
    second = harness.approve("v")
    assert await harness.verify("v", evidence_for(first), evidence_for(second)) == (
        Verdict.UNKNOWN,
        ("human_review_ambiguous",),
    )


@pytest.mark.parametrize(
    "fields",
    [
        "not-a-dict",
        {"request_id": 1, "requester": ["user", "alice"], "tenant_id": "t"},
        {"request_id": "r", "requester": ["user"], "tenant_id": "t"},
        {"request_id": "r", "requester": ["user", 2], "tenant_id": "t"},
        {"request_id": "r", "requester": "user:alice", "tenant_id": "t"},
        {"request_id": "r", "requester": ["user", "alice"], "tenant_id": None},
        {"request_id": "r", "requester": ["", "alice"], "tenant_id": "t"},
        {"request_id": "r", "requester": ["user", "  "], "tenant_id": "t"},
    ],
)
async def test_malformed_review_evidence_is_undecided(fields: object) -> None:
    harness = Harness()
    assert await harness.verify("v", snapshot_of({EVIDENCE_KEY: fields})) == (
        Verdict.UNKNOWN,
        ("human_review_malformed",),
    )


async def test_an_approval_is_used_only_by_a_run_of_the_same_requester_and_tenant() -> None:
    harness = Harness()
    value = {"reply": "thanks"}
    request_id = harness.approve(value)
    mallory = PrincipalContext(PrincipalRef("user", "mallory"), REQUESTER, REQUESTER, "tenant-b")
    stolen = await harness.verifier.verify(
        CallsAs(mallory), snapshot_of(value), (evidence_for(request_id),)
    )
    assert stolen.verdict is Verdict.UNKNOWN
    assert [d.code for d in stolen.diagnostics] == ["human_review_principal_mismatch"]
    own = await harness.verifier.verify(
        CallsAs(PRINCIPAL), snapshot_of(value), (evidence_for(request_id),)
    )
    assert own.verdict is Verdict.PASS


async def test_a_caller_without_a_principal_is_undecided() -> None:
    harness = Harness()
    request_id = harness.approve("v")
    result = await harness.verifier.verify(NoCalls(), snapshot_of("v"), (evidence_for(request_id),))
    assert result.verdict is Verdict.UNKNOWN
    assert [d.code for d in result.diagnostics] == ["human_review_principal_missing"]
    assert await harness.verify("v", evidence_for(request_id)) == (Verdict.PASS, ())
