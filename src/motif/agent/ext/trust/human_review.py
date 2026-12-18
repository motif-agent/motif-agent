from dataclasses import dataclass
from typing import Any

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    Verdict,
    VerificationCalls,
    VerificationMethod,
    VerificationResult,
)
from motif.agent.core.checks import require_nonempty_text
from motif.agent.core.digest import Snapshot, snapshot_of, strict_json
from motif.agent.core.mediation.authorization import ApprovalLedger, ApprovalRequest, Decision
from motif.agent.core.mediation.kernel import MediationDenied, Operation, OperationKind, Route
from motif.agent.core.mediation.principal import (
    PrincipalContext,
    PrincipalRef,
    TenantId,
    require_tenant_id,
)

MODULE = "ext/trust/human_review.py"

REVIEW_ACTION = "human_review"
EVIDENCE_KEY = "human_review"


def review_route(dimension_id: str) -> Route:
    return (OperationKind.RELEASE, dimension_id, REVIEW_ACTION)


def review_evidence(request_id: str, principal: PrincipalContext) -> dict[str, Any]:
    requester = principal.requester
    return {
        EVIDENCE_KEY: {
            "request_id": request_id,
            "requester": [requester.kind, requester.id],
            "tenant_id": principal.tenant_id,
        }
    }


@dataclass(frozen=True)
class _Review:
    request_id: str
    requester: PrincipalRef
    tenant_id: TenantId

    @property
    def principal(self) -> PrincipalContext:
        return PrincipalContext(
            requester=self.requester,
            actor=self.requester,
            service=self.requester,
            tenant_id=self.tenant_id,
        )


class _MalformedReview(ValueError):
    pass


def _review_in(item: Snapshot) -> _Review | None:
    try:
        document = strict_json(item.content)
    except (ValueError, RecursionError):
        return None
    if not isinstance(document, dict) or EVIDENCE_KEY not in document:
        return None
    fields = document[EVIDENCE_KEY]
    if not isinstance(fields, dict):
        raise _MalformedReview
    request_id = fields.get("request_id")
    requester = fields.get("requester")
    tenant_id = fields.get("tenant_id")
    if not (
        isinstance(request_id, str)
        and isinstance(tenant_id, str)
        and isinstance(requester, list)
        and len(requester) == 2
        and all(isinstance(part, str) for part in requester)
    ):
        raise _MalformedReview
    try:
        return _Review(
            request_id,
            PrincipalRef(requester[0], requester[1]),
            require_tenant_id(MODULE, "tenant_id", tenant_id),
        )
    except ValueError:
        raise _MalformedReview from None


def _undecided(code: str) -> VerificationResult:
    return VerificationResult(Verdict.UNKNOWN, (Diagnostic(code),))


class HumanReviewVerifier:
    verifier_id = "human-review"
    verifier_version = "1"
    method = VerificationMethod.HUMAN
    independent_of_generator = True

    def __init__(self, ledger: ApprovalLedger, dimension_id: str, claim: str) -> None:
        require_nonempty_text(MODULE, "dimension_id", dimension_id)
        require_nonempty_text(MODULE, "claim", claim)
        if not ledger.requirements.requires(review_route(dimension_id)):
            raise ValueError(f"{MODULE}: ledger: no reviewer requirement for '{dimension_id}'")
        self._ledger = ledger
        self._dimension_id = dimension_id
        self._claim = claim

    @property
    def dimension_id(self) -> str:
        return self._dimension_id

    @property
    def claim(self) -> str:
        return self._claim

    def target_of(self, subject_digest: str) -> str:
        return snapshot_of(
            {"dimension": self._dimension_id, "claim": self._claim, "subject": subject_digest}
        ).digest

    def request_review(self, principal: PrincipalContext, value: Any) -> ApprovalRequest:
        return self._ledger.request(
            principal.requester,
            review_route(self._dimension_id),
            self.target_of(snapshot_of(value).digest),
            tenant_id=principal.tenant_id,
        )

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: tuple[Snapshot, ...]
    ) -> VerificationResult:
        try:
            reviews = [review for review in map(_review_in, evidence) if review is not None]
        except _MalformedReview:
            return _undecided("human_review_malformed")
        if not reviews:
            return _undecided("human_review_missing")
        if len(reviews) > 1:
            return _undecided("human_review_ambiguous")
        review = reviews[0]
        caller = getattr(calls, "principal", None)
        if not isinstance(caller, PrincipalContext):
            return _undecided("human_review_principal_missing")
        if caller.requester != review.requester or caller.tenant_id != review.tenant_id:
            return _undecided("human_review_principal_mismatch")
        decision = self._ledger.decision_of(review.request_id)
        if decision is None:
            return _undecided("human_review_pending")
        if decision is Decision.REJECTED:
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("human_review_rejected", self._dimension_id),)
            )
        operation = Operation(
            kind=OperationKind.RELEASE,
            principal=review.principal,
            resource=self._dimension_id,
            action=REVIEW_ACTION,
            payload_digest=self.target_of(subject.digest),
        )
        try:
            self._ledger.consume_for_execution(operation)
        except MediationDenied as denied:
            return _undecided(denied.reason)
        return VerificationResult(Verdict.PASS)


__all__ = [
    "EVIDENCE_KEY",
    "REVIEW_ACTION",
    "HumanReviewVerifier",
    "review_evidence",
    "review_route",
]
