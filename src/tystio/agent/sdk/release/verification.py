from collections.abc import Sequence
from dataclasses import dataclass

from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.receipts import Verdict, context_digest_of
from tystio.agent.kernel.release import ReleaseDecision, ReleaseResult, is_shortfall_reason
from tystio.agent.ports.verification import Verifier
from tystio.agent.sdk.security.release_basis import ReleaseBasis

RELEASE_TARGET = "release"
POLICY_CHANGED = "policy_changed"
RELEASE_POLICY_UNAVAILABLE = "release_policy_unavailable"
UNENFORCED_REASON_PREFIX = "unenforced:"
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
    return is_shortfall_reason(result.reason)


def released_unenforced(judged: ReleaseResult, subject: Snapshot) -> ReleaseResult:
    return ReleaseResult(
        ReleaseDecision.RELEASE,
        subject.content,
        UNENFORCED_REASON_PREFIX + judged.reason,
        judged.diagnostics,
        unenforced=judged.decision,
    )


__all__ = [
    "MAX_RELEASE_EVALUATIONS",
    "POLICY_CHANGED",
    "RELEASE_TARGET",
    "ReleaseJudgement",
    "blocked_by",
    "combine_verdicts",
    "declared_context",
    "identity_of",
    "is_shortfall",
    "released_unenforced",
]
