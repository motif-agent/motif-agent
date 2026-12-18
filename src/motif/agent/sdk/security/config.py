import os
from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import NoReturn

from motif.agent._internal.runtime.policy.holder import PolicyHolder
from motif.agent.kernel.checks import require_nonempty_text
from motif.agent.kernel.environment import (
    Capability,
    EnvironmentEvidence,
    EnvironmentProfile,
    EnvironmentVerifier,
    capabilities_of,
)
from motif.agent.kernel.evidence import EvidenceView
from motif.agent.kernel.operation import OperationKind, Route
from motif.agent.kernel.permission import PrincipalDirectory, ServicePurpose
from motif.agent.kernel.permission_value import Permission
from motif.agent.kernel.policy.view import BundlePhase
from motif.agent.kernel.principal import AllowedDelegations, DelegationProofVerifier
from motif.agent.kernel.signing import SignatureVerifier, Signer
from motif.agent.platform.authorization import ApprovalLedger
from motif.agent.ports.verification import RevocationView
from motif.agent.sdk.errors import SdkError

MODULE = "sdk/security/config.py"

EnvironmentRequirement = frozenset[Capability] | EnvironmentProfile

OUTBOUND_SOURCE_KINDS = frozenset({OperationKind.TOOL_CALL, OperationKind.INVOKE})
DEVELOPMENT_RECEIPT_KEY = b"local-development-key-not-secret"
DEVELOPMENT_LABEL_KEY = b"local-development-label-key-not-secret"
MIN_SIGNING_KEY_BYTES = 32
ENVIRONMENT_VARIABLE = "MOTIF_ENV"
PRODUCTION = "production"
PRODUCTION_NAMES = frozenset({PRODUCTION, "prod", "prd", "live"})


class SecurityPosture(StrEnum):
    SECURE = "secure"
    DEVELOPMENT = "development"


class SecurityConfigurationError(SdkError): ...


class EffectKeyRequired(SecurityConfigurationError): ...


class Protection(StrEnum):
    POLICY_BUNDLE = "policy_bundle"
    RISK_TIERING = "risk_tiering"
    EXECUTION_GUARD = "execution_guard"
    PERMISSION_POLICY = "permission_policy"
    DELEGATION_CONTROL = "delegation_control"
    SIGNED_DELEGATION = "signed_delegation"
    SEALED_RELEASE = "sealed_release"
    APPROVAL = "approval"
    ENVIRONMENT_EVIDENCE = "environment_evidence"
    DURABLE_EFFECT_JOURNAL = "durable_effect_journal"
    RECEIPT_KEY_SECRECY = "receipt_key_secrecy"
    RECEIPT_ASYMMETRIC = "receipt_asymmetric"
    REPLAY_GUARD_DURABLE = "replay_guard_durable"
    STATE_ROLLBACK_FLOOR = "state_rollback_floor"
    LABEL_ASYMMETRIC = "label_asymmetric"
    INFORMATION_FLOW = "information_flow"
    AUDIT = "audit"
    RELEASE_ENFORCEMENT = "release_enforcement"
    RELEASED_RETURNS = "released_returns"


class ProtectionStatus(StrEnum):
    ACTIVE = "active"
    NOT_DECLARED = "not_declared"
    DISABLED = "disabled"


@dataclass(frozen=True)
class ProtectionState:
    protection: Protection
    status: ProtectionStatus
    detail: str


@dataclass(frozen=True)
class SecurityReport:
    posture: SecurityPosture
    protections: tuple[ProtectionState, ...]
    policy_phase: BundlePhase | None
    policy_label: str | None
    execution_denied: bool
    pending_revocations: frozenset[tuple[str, int]] = frozenset()
    granted_permissions: frozenset[Permission] | None = None

    def state_of(self, protection: Protection) -> ProtectionState:
        for state in self.protections:
            if state.protection is protection:
                return state
        raise KeyError(protection)

    def with_status(self, status: ProtectionStatus) -> frozenset[Protection]:
        return frozenset(s.protection for s in self.protections if s.status is status)

    @property
    def active(self) -> frozenset[Protection]:
        return self.with_status(ProtectionStatus.ACTIVE)

    @property
    def disabled(self) -> frozenset[Protection]:
        return self.with_status(ProtectionStatus.DISABLED)

    @property
    def weakened(self) -> bool:
        return bool(self.disabled)


@dataclass(frozen=True)
class SecurityConfig:
    posture: SecurityPosture = SecurityPosture.SECURE
    policy_holder: PolicyHolder | None = None
    principal_directory: PrincipalDirectory | None = None
    purposes: Mapping[str, ServicePurpose] = field(default_factory=dict)
    allowed_delegations: AllowedDelegations | None = None
    delegation_proofs: DelegationProofVerifier | None = None
    allow_unsigned_delegation_chains: bool = False
    allow_unlabeled_sources: bool = False
    approval_ledger: ApprovalLedger | None = None
    approval_routes: frozenset[Route] = frozenset()
    environment_verifier: EnvironmentVerifier | None = None
    environment_evidence: Callable[[], EnvironmentEvidence | None] | None = None
    environment_id: str | None = None
    environment_requirements: Mapping[Route, EnvironmentRequirement] = field(default_factory=dict)
    allow_static_policy: bool = False
    allow_unsealed_release: bool = False
    allow_volatile_effect_journal: bool = False
    allow_volatile_replay_guard: bool = False
    allow_unanchored_state: bool = False
    allow_development_keys: bool = False
    allow_unenforced_release: bool = False
    receipt_key: bytes | None = field(default=None, repr=False)
    receipt_signer: Signer | None = field(default=None, repr=False)
    receipt_verifier: SignatureVerifier | None = None
    allow_symmetric_receipts: bool = False
    label_key: bytes | None = field(default=None, repr=False)
    label_signer: Signer | None = field(default=None, repr=False)
    label_verifier: SignatureVerifier | None = None
    allow_symmetric_labels: bool = False
    audit_principal_key: bytes | None = field(default=None, repr=False)
    evidence_view: EvidenceView | None = None
    receipt_revocations: RevocationView | None = None

    @classmethod
    def development(cls) -> "SecurityConfig":
        return cls(
            posture=SecurityPosture.DEVELOPMENT,
            allow_static_policy=True,
            allow_development_keys=True,
        )

    def __post_init__(self) -> None:
        if type(self.posture) is not SecurityPosture:
            fail(MODULE, "posture", "must be a SecurityPosture member, not an equal string")
        object.__setattr__(self, "purposes", MappingProxyType(dict(self.purposes)))
        object.__setattr__(
            self,
            "environment_requirements",
            MappingProxyType(dict(self.environment_requirements)),
        )


def granted_permissions(directory: object) -> frozenset[Permission] | None:
    """What the directory grants anyone, when it can list that (``granted()``), else None."""
    listed = getattr(directory, "granted", None)
    if not callable(listed):
        return None
    held = listed()
    if not isinstance(held, AbstractSet) or not all(isinstance(p, Permission) for p in held):
        fail(MODULE, "principal_directory", "granted() must return a set of Permission")
    return frozenset(held)


def fail(module: str, item: str, reason: str) -> NoReturn:
    raise SecurityConfigurationError(f"{module}: {item}: {reason}")


def production_environment() -> bool:
    """Whether MOTIF_ENV names production: 'production' or an alias such as 'prod'."""
    return os.environ.get(ENVIRONMENT_VARIABLE, "").strip().lower() in PRODUCTION_NAMES


def require_secure_posture(target: object) -> SecurityReport:
    report_of = getattr(target, "security_report", None)
    if not callable(report_of):
        report_of = getattr(getattr(target, "runtime", None), "security_report", None)
    if not callable(report_of):
        fail(
            MODULE, "require_secure_posture", f"{type(target).__name__} is not a Runtime or an App"
        )
    report = report_of()
    if not isinstance(report, SecurityReport):
        fail(MODULE, "require_secure_posture", "security_report() did not return a SecurityReport")
    if report.posture is not SecurityPosture.SECURE:
        fail(MODULE, "posture", f"is {report.posture.value}; the SECURE posture is required")
    if report.weakened:
        disabled = sorted(protection.value for protection in report.disabled)
        fail(MODULE, "security_report", f"is weakened; disabled protections: {disabled}")
    return report


def environment_capabilities(config: SecurityConfig) -> dict[Route, frozenset[Capability]]:
    resolved: dict[Route, frozenset[Capability]] = {}
    for route, requirement in config.environment_requirements.items():
        if isinstance(requirement, EnvironmentProfile):
            resolved[route] = capabilities_of(requirement)
        else:
            resolved[route] = frozenset(requirement)
    return resolved


@dataclass(frozen=True)
class SigningPath:
    name: str
    key: bytes | None = field(repr=False)
    signer: Signer | None = field(repr=False)
    verifier: SignatureVerifier | None
    allow_symmetric: bool
    development_key: bytes = field(repr=False)

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "name", self.name)

    @property
    def plural(self) -> str:
        return f"{self.name}s"

    @property
    def symmetric_opt_out(self) -> str:
        return f"allow_symmetric_{self.plural}"

    @property
    def uses_development_key(self) -> bool:
        return self.verifier is None and self.key is None

    @property
    def symmetric_key(self) -> bytes:
        return self.development_key if self.key is None else self.key


def receipt_signing(config: SecurityConfig) -> SigningPath:
    return SigningPath(
        "receipt",
        config.receipt_key,
        config.receipt_signer,
        config.receipt_verifier,
        config.allow_symmetric_receipts,
        DEVELOPMENT_RECEIPT_KEY,
    )


def label_signing(config: SecurityConfig) -> SigningPath:
    return SigningPath(
        "label",
        config.label_key,
        config.label_signer,
        config.label_verifier,
        config.allow_symmetric_labels,
        DEVELOPMENT_LABEL_KEY,
    )


__all__ = [
    "EffectKeyRequired",
    "MIN_SIGNING_KEY_BYTES",
    "Protection",
    "ProtectionState",
    "ProtectionStatus",
    "SecurityConfig",
    "SecurityConfigurationError",
    "SecurityPosture",
    "SecurityReport",
    "SigningPath",
    "require_secure_posture",
]
