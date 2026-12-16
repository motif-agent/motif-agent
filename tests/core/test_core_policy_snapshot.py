from datetime import UTC, datetime, timedelta

from app_support import BUNDLE_KEY
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.policy.bundle import PolicyBundle, RiskTier
from motif.agent.core.policy.holder import BundlePhase, PolicyHolder
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import wall_clock
from motif.agent.core.signing import HmacVerifier
from motif.agent.ext.trust.authoring import seal
from motif.agent.sdk.security.signing import HmacSigner

ROUTE = (OperationKind.MODEL_CALL, "model", "generate")


def bundle(version: int, required: frozenset[str]) -> PolicyBundle:
    now = datetime.now(UTC)
    return seal(
        HmacSigner(BUNDLE_KEY),
        PolicyBundle(
            bundle_id="central",
            version=version,
            issued_at=now,
            soft_expires_at=now + timedelta(hours=1),
            hard_expires_at=now + timedelta(hours=4),
            layers=(PolicyLayer("org", required_dimensions=required),),
            default_risk=RiskTier.LOW,
        ),
    )


def test_a_snapshot_without_a_bundle_refuses_with_no_policy() -> None:
    snapshot = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock).snapshot()
    assert snapshot.phase is BundlePhase.NONE
    assert snapshot.label == "bundle:none"
    assert snapshot.effective_policy() is None
    assert snapshot.denial_reason(ROUTE) == RefusalReason.NO_POLICY_BUNDLE


def test_a_snapshot_keeps_the_bundle_it_was_taken_from_after_a_newer_one_arrives() -> None:
    holder = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock)
    holder.offer(bundle(1, frozenset({"first"})))
    before = holder.snapshot()
    holder.offer(bundle(2, frozenset({"first", "second"})))
    after = holder.snapshot()
    effective_before = before.effective_policy()
    effective_after = after.effective_policy()
    assert effective_before is not None and effective_after is not None
    assert (before.label, effective_before.required_dimensions) == (
        "bundle:central@1",
        frozenset({"first"}),
    )
    assert (after.label, effective_after.required_dimensions) == (
        "bundle:central@2",
        frozenset({"first", "second"}),
    )


def test_a_revoked_snapshot_names_the_revocation_in_its_label_and_refusal() -> None:
    holder = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock)
    holder.offer(bundle(1, frozenset()))
    holder.revoke("central", 1)
    snapshot = holder.snapshot()
    assert snapshot.phase is BundlePhase.REVOKED
    assert snapshot.label == "bundle:central@1:revoked"
    assert snapshot.effective_policy() is None
    assert snapshot.denial_reason(ROUTE) == RefusalReason.BUNDLE_REVOKED
    assert holder.policy_version == snapshot.label
