from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from motif.agent.core.assurance.receipt import (
    Receipt,
    ReceiptState,
    Verdict,
    Verifier,
    context_digest_of,
)
from motif.agent.core.assurance.release import ReleaseDecision, ReleasePolicy, ReleaseResult
from motif.agent.core.digest import Snapshot
from motif.agent.sdk.security.config import ReleaseBasis

if TYPE_CHECKING:
    from motif.agent.sdk.execution.runtime import Runtime

RELEASE_TARGET = "release"
POLICY_CHANGED = "policy_changed"
RELEASE_POLICY_UNAVAILABLE = "release_policy_unavailable"
UNENFORCED_REASON_PREFIX = "unenforced:"
SHORTFALL_REASON_PREFIXES = (
    "failed:",
    "unknown:",
    "missing_receipt:",
    "insufficient_assurance:",
    "human_review:",
)
MAX_RELEASE_EVALUATIONS = 3

type VerifierIdentity = tuple[str, str, str]


@dataclass(frozen=True)
class ReleaseJudgement:
    result: ReleaseResult
    basis: ReleaseBasis
    policy_version: str


def identity_of(verifier: Verifier) -> VerifierIdentity:
    return (verifier.verifier_id, verifier.verifier_version, verifier.dimension_id)


def declared_context(evidence: Sequence[Snapshot]) -> str | None:
    return context_digest_of(evidence) if evidence else None


def combine_verdicts(verdicts: Sequence[Verdict]) -> Verdict:
    if Verdict.FAIL in verdicts:
        return Verdict.FAIL
    if Verdict.UNKNOWN in verdicts:
        return Verdict.UNKNOWN
    if Verdict.NOT_APPLICABLE in verdicts:
        return Verdict.NOT_APPLICABLE
    return Verdict.PASS


def blocked_by(basis: ReleaseBasis) -> ReleaseResult:
    reason = basis.denial or RELEASE_POLICY_UNAVAILABLE
    return ReleaseResult(ReleaseDecision.BLOCK, None, reason, basis.diagnostics)


def is_shortfall(result: ReleaseResult) -> bool:
    if result.decision is ReleaseDecision.RELEASE:
        return False
    return result.reason.startswith(SHORTFALL_REASON_PREFIXES)


def released_unenforced(judged: ReleaseResult, subject: Snapshot) -> ReleaseResult:
    return ReleaseResult(
        ReleaseDecision.RELEASE,
        subject.content,
        UNENFORCED_REASON_PREFIX + judged.reason,
        judged.diagnostics,
        unenforced=judged.decision,
    )


def is_expired(runtime: "Runtime", receipt: Receipt) -> bool:
    return runtime.clock() >= receipt.expires_at


def is_superseded(runtime: "Runtime", held: Receipt, newer: Receipt) -> bool:
    if held.tag == newer.tag:
        return False
    if held.subject_digest != newer.subject_digest:
        return False
    if held.verifier_identity != newer.verifier_identity:
        return False
    return (
        held.verdict is Verdict.UNKNOWN
        or is_expired(runtime, held)
        or runtime.authority.standing_of(held) is ReceiptState.POLICY_MISMATCH
    )


def uncovered_verifiers(
    runtime: "Runtime",
    policy: ReleasePolicy,
    evidence: Sequence[Snapshot],
    own: Collection[Receipt],
    adopted: Collection[Receipt],
) -> list[Verifier]:
    context = context_digest_of(evidence)
    declared = declared_context(evidence)
    authority = runtime.authority

    def bound(receipt: Receipt) -> bool:
        return receipt.context_digest == context or authority.ignores_evidence(receipt)

    covered = {
        receipt.verifier_identity
        for receipt in own
        if (declared is None or bound(receipt))
        and authority.standing_of(receipt) is not ReceiptState.POLICY_MISMATCH
    }
    covered.update(receipt.verifier_identity for receipt in adopted if bound(receipt))
    return [
        verifier
        for dimension_id in sorted(policy.referenced_dimensions)
        for verifier in runtime.verifiers_for(dimension_id)
        if identity_of(verifier) not in covered
    ]


__all__ = [
    "MAX_RELEASE_EVALUATIONS",
    "POLICY_CHANGED",
    "RELEASE_TARGET",
    "ReleaseJudgement",
    "blocked_by",
    "combine_verdicts",
    "declared_context",
    "identity_of",
    "is_expired",
    "is_shortfall",
    "is_superseded",
    "released_unenforced",
    "uncovered_verifiers",
]
