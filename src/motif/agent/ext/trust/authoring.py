import secrets
from dataclasses import replace
from datetime import datetime, timedelta

from motif.agent.core.checks import require_nonempty_text
from motif.agent.core.digest import digest_of_bytes
from motif.agent.core.mediation.authorization import (
    ApprovalGrant,
    ApprovalLedger,
    ApprovalRequest,
    Decision,
    grant_payload,
)
from motif.agent.core.mediation.environment import Capability, EnvironmentEvidence, evidence_payload
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import PrincipalRef, SignedDelegation, delegation_payload
from motif.agent.core.policy.bundle import PolicyBundle, RelaxationApproval
from motif.agent.core.policy.codec import relaxation_payload, signed_bytes
from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import Signer

MODULE = "ext/trust/authoring.py"
NONCE_BYTES = 16


def seal(signer: Signer, bundle: PolicyBundle) -> PolicyBundle:
    return replace(bundle, tag=signer.sign(signed_bytes(bundle)))


def approve_relaxation(
    signer: Signer, previous: PolicyBundle, bundle: PolicyBundle
) -> RelaxationApproval:
    unsigned = RelaxationApproval(
        bundle.bundle_id,
        previous.version,
        bundle.version,
        digest_of_bytes(signed_bytes(bundle)),
        "",
    )
    return replace(unsigned, tag=signer.sign(relaxation_payload(unsigned)))


class PlatformAttestor:
    def __init__(self, issuer_id: str, signer: Signer, clock: Clock, ttl: timedelta) -> None:
        self._issuer_id = require_nonempty_text(MODULE, "issuer_id", issuer_id)
        self._signer = signer
        self._clock = clock
        self._ttl = ttl

    def attest(
        self, environment_id: str, capabilities: frozenset[Capability]
    ) -> EnvironmentEvidence:
        issued_at = self._clock()
        unsigned = EnvironmentEvidence(
            environment_id, capabilities, self._issuer_id, issued_at, issued_at + self._ttl, ""
        )
        return replace(unsigned, tag=self._signer.sign(evidence_payload(unsigned)))


class ApprovalIssuer:
    def __init__(self, issuer_id: str, signer: Signer, ledger: ApprovalLedger) -> None:
        self._issuer_id = require_nonempty_text(MODULE, "issuer_id", issuer_id)
        self._signer = signer
        self._ledger = ledger

    @property
    def ledger(self) -> ApprovalLedger:
        return self._ledger

    def decide(
        self, request: ApprovalRequest, approver: PrincipalRef, decision: Decision
    ) -> ApprovalGrant | None:
        template = self._ledger.decide(request, approver, decision)
        if template is None:
            return None
        unsigned = replace(template, issuer_id=self._issuer_id)
        grant = replace(unsigned, tag=self._signer.sign(grant_payload(unsigned)))
        self._ledger.accept_grant(grant)
        return grant


class DelegationIssuer:
    def __init__(self, issuer_id: str, signer: Signer, clock: Clock, ttl: timedelta) -> None:
        self._issuer_id = require_nonempty_text(MODULE, "issuer_id", issuer_id)
        self._signer = signer
        self._clock = clock
        self._ttl = ttl

    def issue(
        self,
        requester: PrincipalRef,
        parent: PrincipalRef,
        child: PrincipalRef,
        tenant_id: str,
        *,
        scope: frozenset[Permission] | None = None,
        not_before: datetime | None = None,
    ) -> SignedDelegation:
        start = self._clock() if not_before is None else not_before
        unsigned = SignedDelegation(
            requester,
            parent,
            child,
            tenant_id,
            scope,
            start,
            start + self._ttl,
            secrets.token_hex(NONCE_BYTES),
            self._issuer_id,
        )
        return replace(unsigned, tag=self._signer.sign(delegation_payload(unsigned)))


__all__ = ["ApprovalIssuer", "DelegationIssuer", "PlatformAttestor", "approve_relaxation", "seal"]
