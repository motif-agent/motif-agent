"""DX-008: a hot-loaded bundle is validated against every bound runtime's registry."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app_support import BUNDLE_KEY, TEST_PRINCIPAL, Recorded, secure_kwargs, security_for
from motif.agent import App
from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.assurance.release import ReleaseDecision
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
from motif.agent.sdk import Context, Runtime, Verdict
from motif.agent.sdk.security.config import RELEASE_POLICY_INVALID, _HolderRelease
from motif.agent.sdk.security.signing import HmacSigner


def bundle(version: int, required: set[str]) -> PolicyBundle:
    now = datetime.now(UTC)
    return seal(
        HmacSigner(BUNDLE_KEY),
        PolicyBundle(
            bundle_id="central",
            version=version,
            issued_at=now,
            soft_expires_at=now + timedelta(hours=1),
            hard_expires_at=now + timedelta(hours=4),
            layers=(PolicyLayer("org", required_dimensions=frozenset(required)),),
            default_risk=RiskTier.LOW,
        ),
    )


def build_app(tmp_path: Path) -> tuple[App, PolicyHolder]:
    kwargs = secure_kwargs(tmp_path, required=frozenset({"answer.grounded"}), sink=Recorded())
    app = App.secure(**{**kwargs, "summary": False})

    @app.check("answer.grounded")
    def grounded(subject: object, evidence: object) -> Verdict:
        return Verdict.PASS

    @app.check("answer.safe")
    def safe(subject: object, evidence: object) -> Verdict:
        return Verdict.PASS

    @app.agent
    async def answer(ctx: Context) -> object:
        return await ctx.release({"x": 1})

    return app, kwargs["policy"]


async def test_typo_bundle_is_rejected_and_previous_policy_keeps_releasing(
    tmp_path: Path,
) -> None:
    app, holder = build_app(tmp_path)
    assert app.runtime is not None  # binds the holder to the runtime
    holder.offer(bundle(2, {"answer.grounded", "answer.safe"}))
    assert holder.policy_version == "bundle:central@2"

    with pytest.raises(BundleRejected) as caught:
        holder.offer(bundle(3, {"answer.grounded", "answer.safe", "answer.saef"}))
    assert caught.value.reason is BundleRejection.INVALID_POLICY
    assert "answer.saef" in str(caught.value)
    assert "answer.saef" in caught.value.detail
    assert holder.policy_version == "bundle:central@2"

    result = await app.arun("answer", principal=TEST_PRINCIPAL)
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {"x": 1}
    assert app.runtime.security_report().weakened is False

    holder.offer(bundle(3, {"answer.grounded", "answer.safe"}))
    assert holder.policy_version == "bundle:central@3"


def test_relaxation_still_needs_approval_after_rejection(tmp_path: Path) -> None:
    app, holder = build_app(tmp_path)
    assert app.runtime is not None
    holder.offer(bundle(2, {"answer.grounded", "answer.safe"}))
    with pytest.raises(BundleRejected) as caught:
        holder.offer(bundle(3, {"answer.grounded"}))
    assert caught.value.reason is BundleRejection.RELAXATION_NOT_APPROVED
    with pytest.raises(BundleRejected) as rollback:
        holder.offer(bundle(1, {"answer.grounded", "answer.safe"}))
    assert rollback.value.reason is BundleRejection.ROLLBACK


def test_shared_holder_requires_every_bound_runtime_to_accept(tmp_path: Path) -> None:
    kwargs = secure_kwargs(tmp_path, required=frozenset({"answer.grounded"}), sink=Recorded())
    holder: PolicyHolder = kwargs["policy"]
    narrow = AssuranceRegistry()
    narrow.register("answer.grounded", owner="test")
    wide = AssuranceRegistry()
    wide.register("answer.grounded", owner="test")
    wide.register("answer.safe", owner="test")
    for registry in (narrow, wide):
        Runtime.local(
            registry=registry,
            verifiers=[],
            security=security_for(kwargs),
            audit=Recorded(),
        )
    with pytest.raises(BundleRejected) as caught:
        holder.offer(bundle(2, {"answer.grounded", "answer.safe"}))
    assert caught.value.reason is BundleRejection.INVALID_POLICY
    assert "answer.safe" in caught.value.detail
    assert holder.policy_version == "bundle:central@1"


def test_failing_validator_rejects_closed() -> None:
    holder = PolicyHolder(_verifier(), _clock)

    def broken(candidate: PolicyBundle) -> str | None:
        raise RuntimeError("boom")

    holder.add_validator(broken)
    with pytest.raises(BundleRejected) as caught:
        holder.offer(bundle(1, set()))
    assert caught.value.reason is BundleRejection.INVALID_POLICY
    assert holder.current is None


def test_invalid_basis_names_the_dimension() -> None:
    holder = PolicyHolder(_verifier(), _clock)
    holder.offer(bundle(1, {"answer.saef"}))
    registry = AssuranceRegistry()
    basis = _HolderRelease(holder, registry).basis()
    assert basis.denial == RELEASE_POLICY_INVALID
    assert [(d.code, d.target) for d in basis.diagnostics] == [("unknown_dimension", "answer.saef")]


def _verifier() -> HmacVerifier:
    return HmacVerifier(BUNDLE_KEY)


def _clock() -> datetime:
    return datetime.now(UTC)
