from datetime import UTC, datetime, timedelta

import pytest

from tystio.agent._internal.runtime.labels import DisclosureRule, LabelAuthority, LabelTracker
from tystio.agent._internal.runtime.runs.run_identity import ExternalRunId, OpenRuns, RunSequence
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.environment import (
    EnvironmentEvidence,
    EnvironmentVerifier,
    evidence_payload,
)
from tystio.agent.kernel.labels import ClassificationLevel, Destination, SecurityLabel
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.kernel.principal import (
    AdmitRefusal,
    DelegationProofVerifier,
    PrincipalContext,
    PrincipalRef,
    SignedDelegation,
    delegation_payload,
)
from tystio.agent.kernel.reasons import RefusalReason
from tystio.agent.kernel.signing import HmacVerifier, hmac_tag

KEY = b"k" * 32
START = datetime(2026, 1, 1, tzinfo=UTC)
USER = PrincipalRef("user", "u1")
PARENT = PrincipalRef("agent", "parent")
CHILD = PrincipalRef("agent", "child")
CONFIDENTIAL = SecurityLabel(ClassificationLevel.CONFIDENTIAL)


def clock() -> datetime:
    return START


class RefusingGuard:
    durable = True

    def __init__(self, refusal: AdmitRefusal) -> None:
        self.refusal = refusal

    def admit(self, key: str, run_id: str, expires_at: datetime) -> AdmitRefusal | None:
        return self.refusal


def delegated_principal() -> PrincipalContext:
    unsigned = SignedDelegation(
        requester=USER,
        parent=PARENT,
        child=CHILD,
        tenant_id="t1",
        scope=None,
        not_before=START - timedelta(minutes=1),
        expires_at=START + timedelta(hours=1),
        nonce="n1",
        issuer_id="issuer",
    )
    proof = SignedDelegation(
        **{**vars(unsigned), "tag": hmac_tag(KEY, delegation_payload(unsigned))}
    )
    return PrincipalContext(
        requester=USER,
        actor=CHILD,
        service=PrincipalRef("service", "s"),
        tenant_id="t1",
        delegation_chain=(PARENT,),
        delegation_proofs=(proof,),
    )


@pytest.mark.parametrize(
    ("refusal", "reason"),
    [
        (AdmitRefusal.REPLAYED, RefusalReason.DELEGATION_REPLAYED),
        (AdmitRefusal.STATE_FAILED, RefusalReason.DELEGATION_REPLAY_STATE_FAILED),
        (AdmitRefusal.CLOCK_REGRESSED, RefusalReason.DELEGATION_REPLAY_CLOCK_REGRESSED),
        (AdmitRefusal.UNENCODABLE, RefusalReason.DELEGATION_REPLAY_UNENCODABLE),
        (AdmitRefusal.CAPACITY, RefusalReason.DELEGATION_REPLAY_CAPACITY_EXCEEDED),
        (AdmitRefusal.ENTRY_TOO_LARGE, RefusalReason.DELEGATION_REPLAY_ENTRY_TOO_LARGE),
    ],
)
def test_each_replay_guard_refusal_keeps_its_own_reason(
    refusal: AdmitRefusal, reason: RefusalReason
) -> None:
    verifier = DelegationProofVerifier(
        {"issuer": HmacVerifier(KEY)}, clock, replay_guard=RefusingGuard(refusal)
    )
    assert verifier.violation(delegated_principal(), "run-1") == reason


def signed_evidence(issued_at: datetime) -> EnvironmentEvidence:
    unsigned = EnvironmentEvidence(
        "env", frozenset(), "issuer", issued_at, issued_at + timedelta(hours=2), ""
    )
    return EnvironmentEvidence(
        **{**vars(unsigned), "tag": hmac_tag(KEY, evidence_payload(unsigned))}
    )


def test_environment_evidence_issued_in_the_future_is_not_yet_valid() -> None:
    verifier = EnvironmentVerifier({"issuer": HmacVerifier(KEY)}, clock)
    future = signed_evidence(START + timedelta(minutes=5))
    assert verifier.check(future, "env", frozenset()) == RefusalReason.EVIDENCE_NOT_YET_VALID
    assert verifier.check(signed_evidence(START), "env", frozenset()) is None


def confidential_rule() -> tuple[DisclosureRule, str]:
    runs = OpenRuns()
    identity = RunSequence().allocate(ExternalRunId(START, "r1"))
    runs.admit(identity, max_open=1, max_suspended=1)
    tracker = LabelTracker(open_runs=runs)
    tracker.observe(identity.key, CONFIDENTIAL)
    authority = LabelAuthority("issuer", HmacVerifier(KEY), {}, open_runs=runs)
    rule = DisclosureRule(
        tracker,
        authority,
        {"vault": Destination("vault", CONFIDENTIAL)},
        frozenset({OperationKind.RELEASE}),
    )
    return rule, identity.key


@pytest.mark.parametrize(
    ("destination", "reason"),
    [("elsewhere", RefusalReason.UNKNOWN_DESTINATION), ("vault", None)],
)
def test_a_release_destination_is_judged_alike_by_the_kernel_and_the_release_path(
    destination: str, reason: RefusalReason | None
) -> None:
    rule, run_id = confidential_rule()
    digest = snapshot_of({"salary": 1}).digest
    operation = Operation(
        kind=OperationKind.RELEASE,
        principal=delegated_principal(),
        resource=destination,
        action="release",
        payload_digest=digest,
        run_id=run_id,
    )
    assert rule(operation) == reason
    assert rule.release_denial(run_id, digest, destination) == reason
