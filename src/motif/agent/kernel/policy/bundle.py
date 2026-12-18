from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from motif.agent.kernel.checks import require_nonempty_text
from motif.agent.kernel.operation import Route
from motif.agent.kernel.policy.layers import EffectivePolicy, PolicyLayer, combine

MODULE = "kernel/policy/bundle.py"


class RiskTier(StrEnum):
    LOW = "low"
    HIGH = "high"


class BundleRejection(StrEnum):
    MALFORMED = "malformed"
    FORGED = "forged"
    EXPIRED = "expired"
    REVOKED = "revoked"
    WRONG_BUNDLE = "wrong_bundle"
    ROLLBACK = "rollback"
    RELAXATION_NOT_APPROVED = "relaxation_not_approved"
    STATE_UNAVAILABLE = "state_unavailable"
    INVALID_POLICY = "invalid_policy"
    """A validator bound to the holder (each runtime's registry check) refused the bundle."""


class BundleRejected(Exception):
    def __init__(self, reason: BundleRejection, detail: str = "") -> None:
        suffix = f": {detail}" if detail else ""
        super().__init__(f"{MODULE}: rejection: {reason.value}{suffix}")
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class RouteRisk:
    route: Route
    tier: RiskTier


@dataclass(frozen=True)
class PolicyBundle:
    bundle_id: str
    version: int
    issued_at: datetime
    soft_expires_at: datetime
    hard_expires_at: datetime
    layers: tuple[PolicyLayer, ...]
    route_risks: tuple[RouteRisk, ...] = ()
    default_risk: RiskTier = RiskTier.HIGH
    tag: str = ""

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "bundle_id", self.bundle_id)

    def risk_of(self, route: Route) -> RiskTier:
        for entry in self.route_risks:
            if entry.route == route:
                return entry.tier
        return self.default_risk

    def effective_policy(self) -> EffectivePolicy:
        return combine(self.layers)


@dataclass(frozen=True)
class RelaxationApproval:
    bundle_id: str
    from_version: int
    to_version: int
    bundle_digest: str
    tag: str

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "bundle_id", self.bundle_id)
        require_nonempty_text(MODULE, "bundle_digest", self.bundle_digest)


def is_well_formed(bundle: PolicyBundle) -> bool:
    instants = (bundle.issued_at, bundle.soft_expires_at, bundle.hard_expires_at)
    if any(instant.tzinfo is None for instant in instants):
        return False
    if isinstance(bundle.version, bool) or bundle.version < 1:
        return False
    if not bundle.issued_at <= bundle.soft_expires_at <= bundle.hard_expires_at:
        return False
    routes = [entry.route for entry in bundle.route_risks]
    return len(routes) == len(set(routes))


def _routes_of(*bundles: PolicyBundle) -> set[Route]:
    return {entry.route for bundle in bundles for entry in bundle.route_risks}


def relaxes(previous: PolicyBundle, successor: PolicyBundle) -> bool:
    before = previous.effective_policy()
    after = successor.effective_policy()
    if not after.required_dimensions >= before.required_dimensions:
        return True
    if not after.forbidden_permissions >= before.forbidden_permissions:
        return True
    if before.allowed_permissions is not None:
        if after.allowed_permissions is None:
            return True
        if not after.allowed_permissions <= before.allowed_permissions:
            return True
    if not after.requirements >= before.requirements:
        return True
    if not after.human_review_dimensions >= before.human_review_dimensions:
        return True
    if not after.revisable_dimensions <= before.revisable_dimensions:
        return True
    if previous.default_risk is RiskTier.HIGH and successor.default_risk is RiskTier.LOW:
        return True
    return any(
        previous.risk_of(route) is RiskTier.HIGH and successor.risk_of(route) is RiskTier.LOW
        for route in _routes_of(previous, successor)
    )


__all__ = [
    "BundleRejected",
    "BundleRejection",
    "PolicyBundle",
    "RelaxationApproval",
    "RiskTier",
    "RouteRisk",
    "relaxes",
]
