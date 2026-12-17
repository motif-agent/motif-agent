from datetime import UTC, datetime, timedelta

import pytest

from motif.agent.core.digest import digest_of_bytes
from motif.agent.core.mediation.authorization import (
    ApprovalError,
    ApprovalLedger,
    ApprovalRequirement,
    ApprovalRequirements,
    Decision,
    grant_payload,
)
from motif.agent.core.mediation.environment import Capability, EnvironmentVerifier, evidence_payload
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef, delegation_payload
from motif.agent.core.policy.bundle import PolicyBundle, RelaxationApproval, RiskTier
from motif.agent.core.policy.codec import relaxation_payload, signed_bytes
from motif.agent.ext.trust.asymmetric import Ed25519Signer, Ed25519Verifier, generate_private_key
from motif.agent.ext.trust.authoring import (
    ApprovalIssuer,
    DelegationIssuer,
    PlatformAttestor,
    approve_relaxation,
    seal,
)

T0 = datetime(2026, 2, 1, tzinfo=UTC)
ALICE = PrincipalRef("user", "alice")
BOB = PrincipalRef("user", "bob")
AGENT = PrincipalRef("agent", "a1")
ROUTE = (OperationKind.TOOL_CALL, "crm", "delete")


class Keys:
    def __init__(self, key_id: str = "issuer") -> None:
        key = generate_private_key()
        self.signer = Ed25519Signer(key_id, key)
        self.verifier = Ed25519Verifier(key_id, key.public_key())


def bundle(version: int = 1) -> PolicyBundle:
    return PolicyBundle(
        bundle_id="b",
        version=version,
        issued_at=T0,
        soft_expires_at=T0 + timedelta(days=1),
        hard_expires_at=T0 + timedelta(days=2),
        layers=(),
        default_risk=RiskTier.LOW,
    )


def test_seal_signs_the_unsigned_bundle_bytes() -> None:
    keys = Keys()
    sealed = seal(keys.signer, bundle())
    assert sealed.tag
    assert sealed.bundle_id == "b" and sealed.version == 1
    assert keys.verifier.verify(signed_bytes(sealed), sealed.tag)
    assert signed_bytes(sealed) == signed_bytes(bundle())
    assert not keys.verifier.verify(signed_bytes(bundle(2)), sealed.tag)


def test_approve_relaxation_binds_versions_and_digest() -> None:
    keys = Keys()
    previous, upcoming = seal(keys.signer, bundle(1)), seal(keys.signer, bundle(2))
    approval = approve_relaxation(keys.signer, previous, upcoming)
    assert (approval.bundle_id, approval.from_version, approval.to_version) == ("b", 1, 2)
    assert approval.bundle_digest == digest_of_bytes(signed_bytes(upcoming))
    assert keys.verifier.verify(relaxation_payload(approval), approval.tag)
    forged = RelaxationApproval("b", 1, 3, approval.bundle_digest, approval.tag)
    assert not keys.verifier.verify(relaxation_payload(forged), forged.tag)


def test_platform_attestor_issues_verifiable_evidence() -> None:
    keys = Keys("platform")
    clock_now = [T0]
    attestor = PlatformAttestor("platform", keys.signer, lambda: clock_now[0], timedelta(minutes=5))
    capabilities = frozenset({Capability.NETWORK_MEDIATION, Capability.PROCESS_ISOLATION})
    evidence = attestor.attest("env-1", capabilities)
    assert (evidence.environment_id, evidence.issuer_id) == ("env-1", "platform")
    assert (evidence.issued_at, evidence.expires_at) == (T0, T0 + timedelta(minutes=5))
    assert evidence.capabilities == capabilities
    assert keys.verifier.verify(evidence_payload(evidence), evidence.tag)
    verifier = EnvironmentVerifier({"platform": keys.verifier}, lambda: clock_now[0])
    assert verifier.check(evidence, "env-1", frozenset({Capability.NETWORK_MEDIATION})) is None
    assert verifier.check(evidence, "env-2", frozenset()) == "environment_mismatch"
    clock_now[0] = T0 + timedelta(minutes=5)
    assert verifier.check(evidence, "env-1", frozenset()) == "evidence_expired"


def test_delegation_issuer_signs_scoped_proofs_with_fresh_nonces() -> None:
    keys = Keys("idp")
    issuer = DelegationIssuer("idp", keys.signer, lambda: T0, timedelta(hours=1))
    scope = frozenset({Permission("crm", "read")})
    first = issuer.issue(ALICE, ALICE, AGENT, "tenant", scope=scope)
    second = issuer.issue(
        ALICE, ALICE, AGENT, "tenant", scope=None, not_before=T0 + timedelta(hours=2)
    )
    assert (first.not_before, first.expires_at) == (T0, T0 + timedelta(hours=1))
    assert (second.not_before, second.expires_at) == (
        T0 + timedelta(hours=2),
        T0 + timedelta(hours=3),
    )
    assert first.scope == scope and second.scope is None
    assert first.nonce != second.nonce and len(first.nonce) == 32
    assert first.issuer_id == "idp"
    assert keys.verifier.verify(delegation_payload(first), first.tag)
    assert keys.verifier.verify(delegation_payload(second), second.tag)


def make_ledger(keys: Keys) -> ApprovalLedger:
    requirement = ApprovalRequirement(frozenset({BOB}), timedelta(hours=1))
    return ApprovalLedger(
        verifier=keys.verifier,
        clock=lambda: T0,
        policy_version="p1",
        requirements=ApprovalRequirements({ROUTE: requirement}),
    )


def operation(payload_digest: str) -> Operation:
    return Operation(
        kind=ROUTE[0],
        principal=PrincipalContext(ALICE, ALICE, ALICE, "tenant"),
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=payload_digest,
    )


def test_approval_issuer_signs_and_registers_grants() -> None:
    keys = Keys("approvals")
    issuer = ApprovalIssuer("approvals", keys.signer, make_ledger(keys))
    ledger = issuer.ledger
    request = ledger.request(ALICE, ROUTE, "d" * 64, tenant_id="tenant")
    grant = issuer.decide(request, BOB, Decision.APPROVED)
    assert grant is not None
    assert (grant.issuer_id, grant.approver, grant.request_id) == (
        "approvals",
        BOB,
        request.request_id,
    )
    assert keys.verifier.verify(grant_payload(grant), grant.tag)
    assert ledger.usable_grant_reason(operation("d" * 64)) is None
    ledger.consume_for_execution(operation("d" * 64))
    assert ledger.usable_grant_reason(operation("d" * 64)) == "approval_consumed"
    rejected_request = ledger.request(ALICE, ROUTE, "e" * 64, tenant_id="tenant")
    assert issuer.decide(rejected_request, BOB, Decision.REJECTED) is None
    assert ledger.decision_of(rejected_request.request_id) is Decision.REJECTED
    with pytest.raises(ApprovalError, match="approver_is_requester"):
        issuer.decide(
            ledger.request(ALICE, ROUTE, "f" * 64, tenant_id="tenant"), ALICE, Decision.APPROVED
        )


def test_a_grant_signed_by_the_wrong_key_is_refused() -> None:
    ledger = make_ledger(Keys("approvals"))
    impostor = ApprovalIssuer("approvals", Keys("approvals").signer, ledger)
    request = ledger.request(ALICE, ROUTE, "d" * 64, tenant_id="tenant")
    with pytest.raises(ApprovalError, match="approval_forged"):
        impostor.decide(request, BOB, Decision.APPROVED)
    assert ledger.usable_grant_reason(operation("d" * 64)) == "approval_missing"
