from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app_support import BUNDLE_KEY, TEST_PRINCIPAL, Recorded, secure_kwargs, security_for
from tystio.agent import App
from tystio.agent._internal.runtime.policy.holder import PolicyHolder
from tystio.agent.ext.storage.state_log import FileStateLog
from tystio.agent.ext.trust.authoring import seal
from tystio.agent.kernel.dimensions import AssuranceRegistry
from tystio.agent.kernel.policy.bundle import (
    BundleRejected,
    BundleRejection,
    PolicyBundle,
    RiskTier,
)
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.kernel.policy.view import BundlePhase
from tystio.agent.kernel.release import ReleaseDecision
from tystio.agent.kernel.signing import HmacVerifier
from tystio.agent.ports.state_log import StateMode
from tystio.agent.sdk import Context, Runtime, Verdict
from tystio.agent.sdk.security.release_basis import RELEASE_POLICY_INVALID, HolderRelease
from tystio.agent.sdk.security.signing import HmacSigner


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
    assert app.runtime is not None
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
    basis = HolderRelease(holder, registry).basis()
    assert basis.denial == RELEASE_POLICY_INVALID
    assert [(d.code, d.target) for d in basis.diagnostics] == [("unknown_dimension", "answer.saef")]


def test_a_validator_added_later_checks_the_bundle_restored_from_the_state_log(
    tmp_path: Path,
) -> None:
    path = tmp_path / "policy.log"
    log = FileStateLog(path)
    first = PolicyHolder(_verifier(), _clock, state_log=log, state_mode=StateMode.BOOTSTRAP)
    first.offer(bundle(1, {"answer.saef"}))
    log_id = first.state_log_id
    log.close()
    restored = PolicyHolder(
        _verifier(),
        _clock,
        state_log=FileStateLog(path),
        state_mode=StateMode.RESTORE,
        expected_log_id=log_id,
    )
    assert restored.policy_version == "bundle:central@1"
    registry = AssuranceRegistry()
    registry.register("answer.grounded", owner="test")
    with pytest.raises(BundleRejected) as caught:
        restored.add_validator(HolderRelease(restored, registry).problem)
    assert caught.value.reason is BundleRejection.INVALID_POLICY
    assert "answer.saef" in caught.value.detail
    restored.offer(bundle(2, {"answer.grounded", "answer.saef"}))
    assert restored.policy_version == "bundle:central@2"


def test_a_validator_added_later_does_not_check_a_bundle_that_is_no_longer_in_force() -> None:
    now = [datetime.now(UTC)]
    holder = PolicyHolder(_verifier(), lambda: now[0])
    holder.offer(bundle(1, {"answer.saef"}))
    now[0] += timedelta(hours=5)
    holder.add_validator(lambda candidate: "refused")
    assert holder.phase() is BundlePhase.EXPIRED
    assert holder.effective_policy() is None


def test_a_failing_validator_added_later_refuses_the_current_bundle() -> None:
    holder = PolicyHolder(_verifier(), _clock)
    holder.offer(bundle(1, set()))

    def broken(candidate: PolicyBundle) -> str | None:
        raise RuntimeError("boom")

    with pytest.raises(BundleRejected, match="validator failed: RuntimeError"):
        holder.add_validator(broken)
    holder.add_validator(lambda candidate: None)
    holder.offer(bundle(2, set()))
    assert holder.policy_version == "bundle:central@2"


def _verifier() -> HmacVerifier:
    return HmacVerifier(BUNDLE_KEY)


def _clock() -> datetime:
    return datetime.now(UTC)


class SteppingClock:
    def __init__(self, now: datetime) -> None:
        self.now = now
        self.later: datetime | None = None

    def __call__(self) -> datetime:
        current = self.now
        if self.later is not None:
            self.now = self.later
        return current


def test_the_release_basis_and_version_come_from_one_view_of_the_holder() -> None:
    sealed = bundle(1, set())
    clock = SteppingClock(sealed.issued_at)
    holder = PolicyHolder(_verifier(), clock)
    holder.offer(sealed)
    clock.later = sealed.hard_expires_at
    version, basis = HolderRelease(holder, AssuranceRegistry()).state()
    assert version == "bundle:central@1"
    assert basis.denial is None
    assert basis.policy is not None
    version, basis = HolderRelease(holder, AssuranceRegistry()).state()
    assert (version, basis.denial, basis.policy) == ("bundle:central@1", "bundle_expired", None)


def test_a_revoked_bundle_reports_its_revoked_version_with_its_denial() -> None:
    holder = PolicyHolder(_verifier(), _clock)
    holder.offer(bundle(1, set()))
    holder.revoke("central", 1)
    version, basis = HolderRelease(holder, AssuranceRegistry()).state()
    assert version == "bundle:central@1:revoked"
    assert basis.denial == "bundle_revoked"


async def test_a_policy_offered_during_a_run_judges_the_rest_of_that_run(tmp_path: Path) -> None:
    sink = Recorded()
    kwargs = secure_kwargs(tmp_path, required=frozenset({"answer.grounded"}), sink=sink)
    holder: PolicyHolder = kwargs["policy"]
    app = App.secure(**{**kwargs, "summary": False})
    started_under = holder.policy_version

    @app.check("answer.grounded")
    def grounded(subject: object, evidence: object) -> Verdict:
        return Verdict.PASS

    @app.check("answer.safe")
    def safe(subject: object, evidence: object) -> Verdict:
        return Verdict.FAIL

    @app.agent
    async def answer(ctx: Context) -> object:
        holder.offer(bundle(5, {"answer.grounded", "answer.safe"}))
        return await ctx.release({"x": 1})

    result = await app.arun("answer", principal=TEST_PRINCIPAL)
    assert result.decision is not ReleaseDecision.RELEASE
    versions = {str(event.event_type): event.policy_version for event in sink.events}
    assert versions["run.started"] == started_under
    assert versions["policy.changed"] == "bundle:central@5"
    assert versions["release.decided"] == "bundle:central@5"
