from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import assert_never

from motif.agent.kernel.checks import require_nonempty_text
from motif.agent.kernel.operation import Route
from motif.agent.kernel.policy.bundle import BundleRejected, BundleRejection, PolicyBundle, RiskTier
from motif.agent.kernel.policy.layers import EffectivePolicy
from motif.agent.kernel.reasons import RefusalReason

MODULE = "kernel/policy/view.py"


NO_BUNDLE_LABEL = "bundle:none"


class BundlePhase(StrEnum):
    NONE = "none"
    FRESH = "fresh"
    DEGRADED = "degraded"
    EXPIRED = "expired"
    REVOKED = "revoked"


IN_FORCE_PHASES = frozenset({BundlePhase.FRESH, BundlePhase.DEGRADED})


class RevocationNotDurable(BundleRejected):
    def __init__(self) -> None:
        Exception.__init__(
            self,
            f"{MODULE}: revocation: is in force in this process only and is not durable",
        )
        self.reason = BundleRejection.STATE_UNAVAILABLE
        self.detail = ""


class PolicyStateInvalid(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"{MODULE}: state: {reason}")
        self.reason = reason


BundleValidator = Callable[[PolicyBundle], str | None]


@dataclass(frozen=True)
class PolicyView:
    """The holder's bundle, phase, version label and pending revocations, read under one lock."""

    label: str
    phase: BundlePhase
    bundle: PolicyBundle | None
    pending_revocations: frozenset[tuple[str, int]] = frozenset()

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "label", self.label)

    def denial_reason(self, route: Route) -> str | None:
        bundle, phase = self.bundle, self.phase
        if bundle is None:
            return RefusalReason.NO_POLICY_BUNDLE
        if phase is BundlePhase.REVOKED:
            return RefusalReason.BUNDLE_REVOKED
        if phase is BundlePhase.EXPIRED:
            return RefusalReason.BUNDLE_EXPIRED
        if phase is BundlePhase.DEGRADED:
            if bundle.risk_of(route) is RiskTier.HIGH:
                return RefusalReason.BUNDLE_STALE_HIGH_RISK
            return None
        if phase is BundlePhase.FRESH or phase is BundlePhase.NONE:
            return None
        assert_never(phase)

    def effective_policy(self) -> EffectivePolicy | None:
        if self.bundle is None or self.phase not in IN_FORCE_PHASES:
            return None
        return self.bundle.effective_policy()


__all__ = [
    "BundlePhase",
    "BundleValidator",
    "PolicyStateInvalid",
    "PolicyView",
    "RevocationNotDurable",
]
