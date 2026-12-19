from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import pytest

from tystio.agent._internal.runtime.receipts import ReceiptAuthority
from tystio.agent._internal.runtime.release import ReleaseGate, _Evaluation, _strongest
from tystio.agent._internal.runtime.runs.run_identity import OpenRuns
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.receipts import Receipt, Verdict, VerificationMethod, signed_receipt_bytes
from tystio.agent.kernel.release import (
    ReasonKind,
    ReleaseDecision,
    ReleasePolicy,
    Requirement,
    is_shortfall_reason,
)
from tystio.agent.kernel.signing import HmacVerifier, hmac_tag

KEY = b"k" * 32
START = datetime(2026, 1, 1, tzinfo=UTC)
SUBJECT = snapshot_of({"answer": 1})
OTHER = snapshot_of({"answer": 2})
QUALIFIED = frozenset({("v", "1", "core.a"), ("v", "1", "core.b")})
BOTH = ReleasePolicy(frozenset({"core.a", "core.b"}))
ONLY_A = ReleasePolicy(frozenset({"core.a"}))
HUMAN_A = frozenset({Requirement("core.a", frozenset({VerificationMethod.HUMAN}))})
SHORTFALLS = frozenset(
    {
        ReasonKind.FAILED,
        ReasonKind.UNKNOWN,
        ReasonKind.MISSING_RECEIPT,
        ReasonKind.INSUFFICIENT_ASSURANCE,
        ReasonKind.HUMAN_REVIEW,
    }
)


def authority() -> ReceiptAuthority:
    return ReceiptAuthority(
        issuer_id="issuer",
        verifier=HmacVerifier(KEY),
        clock=lambda: START,
        qualified=QUALIFIED,
        policy_version="p",
        open_runs=OpenRuns(),
    )


def receipt(dimension: str, verdict: Verdict = Verdict.PASS, **changes: object) -> Receipt:
    unsigned = Receipt(
        subject_digest=SUBJECT.digest,
        context_digest="context",
        verifier_id="v",
        verifier_version="1",
        dimension_id=dimension,
        verdict=verdict,
        issuer_id="issuer",
        policy_version="p",
        issued_at=START,
        expires_at=START + timedelta(minutes=5),
        tag="",
    )
    unsigned = replace(unsigned, **changes)  # type: ignore[arg-type]
    return replace(unsigned, tag=hmac_tag(KEY, signed_receipt_bytes(unsigned)))


def forged(dimension: str) -> Receipt:
    return replace(receipt(dimension), tag="0" * 64)


@dataclass(frozen=True)
class Case:
    receipts: tuple[Receipt, ...]
    policy: ReleasePolicy
    decision: ReleaseDecision
    reason: str
    sealed: bool = False
    context: str | None = None


CASES = {
    "failed": Case(
        (receipt("core.a", Verdict.FAIL), receipt("core.b")),
        BOTH,
        ReleaseDecision.BLOCK,
        "failed:core.a",
    ),
    "unknown": Case(
        (receipt("core.a", Verdict.UNKNOWN), receipt("core.b")),
        BOTH,
        ReleaseDecision.ABSTAIN,
        "unknown:core.a",
    ),
    "unaccepted_not_applicable": Case(
        (receipt("core.a", Verdict.NOT_APPLICABLE),),
        ONLY_A,
        ReleaseDecision.ABSTAIN,
        "unknown:core.a",
    ),
    "missing_receipt": Case(
        (receipt("core.b"),), BOTH, ReleaseDecision.ABSTAIN, "missing_receipt:core.a"
    ),
    "insufficient_assurance": Case(
        (receipt("core.a"),),
        ReleasePolicy(requirements=HUMAN_A),
        ReleaseDecision.ABSTAIN,
        "insufficient_assurance:core.a",
    ),
    "human_review": Case(
        (receipt("core.a"),),
        ReleasePolicy(requirements=HUMAN_A, human_review_dimensions=frozenset({"core.a"})),
        ReleaseDecision.HUMAN_REVIEW,
        "human_review:core.a",
    ),
    "forged_receipt": Case(
        (forged("core.a"), receipt("core.b")),
        BOTH,
        ReleaseDecision.BLOCK,
        "forged_receipt:core.a",
    ),
    "forged_outside_policy": Case(
        (receipt("core.a"), forged("core.z")),
        ONLY_A,
        ReleaseDecision.BLOCK,
        "forged_receipt:unreferenced_dimension",
        sealed=True,
    ),
    "subject_mismatch": Case(
        (receipt("core.a", subject_digest=OTHER.digest), receipt("core.b")),
        BOTH,
        ReleaseDecision.BLOCK,
        "subject_mismatch:core.a",
    ),
    "invalid_receipt": Case(
        (receipt("core.a", expires_at=START), receipt("core.b")),
        BOTH,
        ReleaseDecision.ABSTAIN,
        "invalid_receipt:core.a:['expired']",
    ),
    "evidence_mismatch": Case(
        (receipt("core.a"),),
        ONLY_A,
        ReleaseDecision.ABSTAIN,
        "evidence_mismatch:core.a",
        context="other-evidence",
    ),
}

# Why: within one decision each pair sorts the shortfall first by its reason text, so only the
# reason kind keeps the integrity failure on top.
OUTRANKING = {
    "forged_beside_a_failure": Case(
        (receipt("core.a", Verdict.FAIL), forged("core.b")),
        BOTH,
        ReleaseDecision.BLOCK,
        "forged_receipt:core.b",
    ),
    "subject_mismatch_beside_a_failure": Case(
        (receipt("core.a", Verdict.FAIL), receipt("core.b", subject_digest=OTHER.digest)),
        BOTH,
        ReleaseDecision.BLOCK,
        "subject_mismatch:core.b",
    ),
    "invalid_beside_insufficient_assurance": Case(
        (receipt("core.a"), receipt("core.b", expires_at=START)),
        ReleasePolicy(frozenset({"core.b"}), requirements=HUMAN_A),
        ReleaseDecision.ABSTAIN,
        "invalid_receipt:core.b:['expired']",
    ),
}


def evaluation_of(case: Case) -> _Evaluation:
    return _Evaluation(
        authority(),
        SUBJECT,
        case.receipts,
        case.policy,
        on_forgery=None,
        diagnostics=None,
        every_member_must_be_authentic=case.sealed,
        context_digest=case.context,
    )


def unmet_of(case: Case) -> list[tuple[ReasonKind, str]]:
    return [(unmet.kind, unmet.reason) for unmet in evaluation_of(case).unmet()]


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_the_gate_withholds_with_the_reason_of_its_kind(case: Case) -> None:
    strongest = _strongest(evaluation_of(case).unmet())
    assert (strongest.decision, strongest.reason) == (case.decision, case.reason)
    if not case.sealed:
        result = ReleaseGate(authority()).release(
            SUBJECT, case.receipts, case.policy, context_digest=case.context
        )
        assert (result.decision, result.content, result.reason) == (
            case.decision,
            None,
            case.reason,
        )


@pytest.mark.parametrize("case", [*CASES.values(), *OUTRANKING.values()])
def test_every_unmet_reason_starts_with_its_kind_and_agrees_on_shortfall(case: Case) -> None:
    found = unmet_of(case)
    assert found
    for kind, reason in found:
        assert reason.startswith(f"{kind}:")
        assert kind.shortfall is (kind in SHORTFALLS)
        assert is_shortfall_reason(reason) is kind.shortfall


def test_the_cases_cover_every_reason_kind() -> None:
    produced = {kind for case in CASES.values() for kind, _ in unmet_of(case)}
    assert produced == set(ReasonKind)


@pytest.mark.parametrize("case", OUTRANKING.values(), ids=OUTRANKING.keys())
def test_an_integrity_failure_outranks_a_shortfall_that_sorts_first(case: Case) -> None:
    result = ReleaseGate(authority()).release(SUBJECT, case.receipts, case.policy)
    assert (result.decision, result.reason) == (case.decision, case.reason)
    assert not is_shortfall_reason(result.reason)


@pytest.mark.parametrize(
    "reason",
    ["snapshot_corrupt", "receipt_set_unsealed", "receipt_set_unauthenticated:expired", "ok"],
)
def test_reasons_outside_the_evaluation_are_not_shortfalls(reason: str) -> None:
    assert not is_shortfall_reason(reason)
