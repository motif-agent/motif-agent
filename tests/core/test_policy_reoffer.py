"""Offering the bundle that is already active is a no-op (restart after restore), never a bypass."""

from datetime import UTC, datetime, timedelta

import pytest

from app_support import BUNDLE_KEY
from motif.agent.core.policy.bundle import (
    BundleRejected,
    BundleRejection,
    PolicyBundle,
    PolicyHolder,
    RiskTier,
)
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.signing import HmacVerifier
from motif.agent.ext.trust.authoring import seal
from motif.agent.sdk.execution.runtime import wall_clock
from motif.agent.sdk.security.signing import HmacSigner


def bundle(version: int, *, required: frozenset[str] = frozenset()) -> PolicyBundle:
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


def test_offering_the_active_bundle_again_is_a_no_op() -> None:
    holder = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock)
    active = bundle(1)
    holder.offer(active)
    holder.offer(active)
    assert holder.policy_version == "bundle:central@1"


def test_an_older_or_different_bundle_is_still_a_rollback() -> None:
    holder = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock)
    holder.offer(bundle(1))
    holder.offer(bundle(2))
    with pytest.raises(BundleRejected) as older:
        holder.offer(bundle(1))
    assert older.value.reason is BundleRejection.ROLLBACK
    with pytest.raises(BundleRejected) as same_version_other_content:
        holder.offer(bundle(2, required=frozenset({"x"})))
    assert same_version_other_content.value.reason is BundleRejection.ROLLBACK


def test_a_revoked_active_bundle_is_not_reactivated_by_offering_it_again() -> None:
    holder = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock)
    active = bundle(1)
    holder.offer(active)
    holder.revoke("central", 1)
    with pytest.raises(BundleRejected) as revoked:
        holder.offer(active)
    assert revoked.value.reason is BundleRejection.REVOKED
