import os
import sys
import warnings
from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import NoReturn

from motif.agent.core.assurance.receipt import Diagnostic
from motif.agent.core.assurance.registry import AssuranceRegistry, RegistryError
from motif.agent.core.assurance.release import ReleasePolicy, dimensions_of
from motif.agent.core.checks import require_nonempty_text
from motif.agent.core.effects.errors import JournalUnavailable
from motif.agent.core.effects.journal import EffectJournal, declares_durability, is_volatile
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.mediation.authorization import (
    ApprovalLedger,
    ApprovalRule,
    ApprovedAdapter,
    approved,
)
from motif.agent.core.mediation.environment import (
    Capability,
    EnvironmentEvidence,
    EnvironmentProfile,
    EnvironmentRule,
    EnvironmentVerifier,
    capabilities_of,
)
from motif.agent.core.mediation.kernel import (
    Adapter,
    ExecutionGuard,
    Kernel,
    Operation,
    OperationKind,
    Route,
    Rule,
)
from motif.agent.core.mediation.permission import (
    PrincipalDirectory,
    ServicePurpose,
    isolates_tenants,
)
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import (
    AllowedDelegations,
    DelegationProofVerifier,
    ReplayGuard,
)
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.policy.bundle import PolicyBundle
from motif.agent.core.policy.genesis import StateMode
from motif.agent.core.policy.holder import BundlePhase, PolicyHolder
from motif.agent.core.policy.layers import EffectivePolicy, PolicyLayer, combine
from motif.agent.core.policy.rules import BundlePermissionRule, BundleRule
from motif.agent.core.signing import SignatureVerifier, Signer, is_symmetric
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.errors import SdkError, SdkWarning

MODULE = "sdk/security/config.py"

EnvironmentRequirement = frozenset[Capability] | EnvironmentProfile

RELEASE_ROUTE: Route = (OperationKind.RELEASE, "release", "release")
DISCLOSURE_KINDS = frozenset(
    {
        OperationKind.MODEL_CALL,
        OperationKind.SERVICE_CALL,
        OperationKind.STATE_WRITE,
        OperationKind.RELEASE,
    }
)
OUTBOUND_SOURCE_KINDS = frozenset({OperationKind.TOOL_CALL, OperationKind.INVOKE})
UNAVAILABLE_DIMENSION = "security.release_policy_unavailable"
RELEASE_POLICY_INVALID = "release_policy_invalid"
UNKNOWN_DIMENSION = "unknown_dimension"
DEVELOPMENT_RECEIPT_KEY = b"local-development-key-not-secret"
DEVELOPMENT_LABEL_KEY = b"local-development-label-key-not-secret"
MIN_SIGNING_KEY_BYTES = 32
ENVIRONMENT_VARIABLE = "MOTIF_ENV"
PRODUCTION = "production"
PRODUCTION_ALIASES = frozenset({"prod", "prd", "live"})
DECLARED_NON_PRODUCTION = frozenset({"development", "dev", "local", "test", "testing", "ci"})
SERVER_LAUNCHERS = frozenset({"gunicorn", "uvicorn", "hypercorn", "daphne", "granian"})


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

    @classmethod
    def development(cls) -> "SecurityConfig":
        return cls(
            posture=SecurityPosture.DEVELOPMENT,
            allow_static_policy=True,
            allow_development_keys=True,
        )

    def __post_init__(self) -> None:
        if type(self.posture) is not SecurityPosture:
            fail("posture", "must be a SecurityPosture member, not an equal string")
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
        fail("principal_directory", "granted() must return a set of Permission")
    return frozenset(held)


def fail(item: str, reason: str) -> NoReturn:
    raise SecurityConfigurationError(f"{MODULE}: {item}: {reason}")


def production_environment() -> bool:
    return os.environ.get(ENVIRONMENT_VARIABLE, "").strip().lower() == PRODUCTION


def _development_risk() -> str | None:
    value = os.environ.get(ENVIRONMENT_VARIABLE, "").strip().lower()
    if value in PRODUCTION_ALIASES:
        return f"{ENVIRONMENT_VARIABLE}={value!r} looks like production"
    if value in DECLARED_NON_PRODUCTION:
        return None
    launcher = os.path.basename(sys.argv[0]) if sys.argv else ""
    if launcher in SERVER_LAUNCHERS:
        return (
            f"the process looks like a {launcher} server and {ENVIRONMENT_VARIABLE} does not "
            "declare a development environment"
        )
    return None


def _warn_of_development_risk(config: "SecurityConfig") -> None:
    if config.posture is not SecurityPosture.DEVELOPMENT:
        return
    risk = _development_risk()
    if risk is not None:
        warnings.warn(
            f"{MODULE}: posture: DEVELOPMENT posture while {risk}; it is not a "
            f"production protection level. Set {ENVIRONMENT_VARIABLE}={PRODUCTION} to refuse it, "
            f"{ENVIRONMENT_VARIABLE}=development to silence this, and call "
            "require_secure_posture(app) at startup to fail fast",
            SdkWarning,
            stacklevel=3,
        )


def _refuse_development_in_production(config: "SecurityConfig") -> None:
    if config.posture is SecurityPosture.DEVELOPMENT and production_environment():
        fail(
            "posture",
            f"{ENVIRONMENT_VARIABLE}={PRODUCTION} does not allow the DEVELOPMENT posture "
            "(App.development, Runtime.development, SecurityConfig.development, OutputGate "
            "without runtime=); build a SECURE runtime with App.secure(...) or "
            "Runtime.local(security=SecurityConfig(...)) and pass it to OutputGate(runtime=...)",
        )


def require_secure_posture(target: object) -> SecurityReport:
    report_of = getattr(target, "security_report", None)
    if not callable(report_of):
        report_of = getattr(getattr(target, "runtime", None), "security_report", None)
    if not callable(report_of):
        fail("require_secure_posture", f"{type(target).__name__} is not a Runtime or an App")
    report = report_of()
    if not isinstance(report, SecurityReport):
        fail("require_secure_posture", "security_report() did not return a SecurityReport")
    if report.posture is not SecurityPosture.SECURE:
        fail("posture", f"is {report.posture.value}; the SECURE posture is required")
    if report.weakened:
        disabled = sorted(protection.value for protection in report.disabled)
        fail("security_report", f"is weakened; disabled protections: {disabled}")
    return report


def environment_capabilities(config: SecurityConfig) -> dict[Route, frozenset[Capability]]:
    resolved: dict[Route, frozenset[Capability]] = {}
    for route, requirement in config.environment_requirements.items():
        if isinstance(requirement, EnvironmentProfile):
            resolved[route] = capabilities_of(requirement)
        else:
            resolved[route] = frozenset(requirement)
    return resolved


def validate_settings(config: SecurityConfig, *, journal: EffectJournal | None = None) -> None:
    """The checks that need the configuration and journal alone, so an App runs them when built."""
    _refuse_development_in_production(config)
    if journal is not None:
        _validate_given_journal(config, journal)
    _validate_exemptions(config)
    _validate_delegation(config)
    _validate_replay_guard(config)
    _validate_state_durability(config)
    _validate_audit_principal_key(config)


def _validate_declarations(
    config: SecurityConfig,
    adapters: Mapping[Route, object],
    policy_layers: Sequence[PolicyLayer] | None,
    journal: EffectJournal | None,
) -> None:
    validate_settings(config)
    _validate_policy(config, policy_layers)
    _validate_journal(config, journal, adapters)
    _validate_approval(config, adapters)
    _validate_environment(config, adapters)


def _validate_audit_principal_key(config: SecurityConfig) -> None:
    key = config.audit_principal_key
    if key is not None and (not isinstance(key, bytes) or len(key) < MIN_SIGNING_KEY_BYTES):
        fail("audit_principal_key", f"must be at least {MIN_SIGNING_KEY_BYTES} bytes")


def _validate_delegation(config: SecurityConfig) -> None:
    proofs = config.delegation_proofs
    if proofs is not None and config.allow_unsigned_delegation_chains:
        fail("allow_unsigned_delegation_chains", "contradicts the configured delegation_proofs")
    if proofs is None and config.allowed_delegations is not None:
        if not config.allow_unsigned_delegation_chains:
            fail(
                "delegation_proofs",
                "are required with allowed_delegations; unsigned chains are self-asserted "
                "and need allow_unsigned_delegation_chains set explicitly",
            )
    if config.allow_unsigned_delegation_chains and config.allowed_delegations is None:
        fail("allow_unsigned_delegation_chains", "has no effect without allowed_delegations")


def _replay_guard_of(config: SecurityConfig) -> ReplayGuard | None:
    proofs = config.delegation_proofs
    return None if proofs is None else proofs.replay_guard


def _replay_guard_is_durable(config: SecurityConfig) -> bool:
    guard = _replay_guard_of(config)
    return guard is not None and guard.durable is True


def _validate_replay_guard(config: SecurityConfig) -> None:
    if config.delegation_proofs is None:
        if config.allow_volatile_replay_guard:
            fail("allow_volatile_replay_guard", "has no effect without delegation_proofs")
        return
    durable = _replay_guard_is_durable(config)
    if durable and config.allow_volatile_replay_guard:
        fail("allow_volatile_replay_guard", "contradicts the durable replay guard")
    if config.posture is SecurityPosture.SECURE and not durable:
        if not config.allow_volatile_replay_guard:
            fail(
                "replay_guard",
                "delegation_proofs need a durable replay guard; a missing or in-memory guard "
                "forgets consumed proofs on restart and needs allow_volatile_replay_guard",
            )


@dataclass(frozen=True)
class DurableStateFacts:
    name: str
    mode: StateMode | None
    anchored: bool
    version_floor: bool

    @property
    def has_rollback_floor(self) -> bool:
        return self.anchored or self.version_floor


def durable_state_facts(config: SecurityConfig) -> tuple[DurableStateFacts, ...]:
    facts: list[DurableStateFacts] = []
    holder = config.policy_holder
    if holder is not None and holder.durable_state:
        facts.append(
            DurableStateFacts(
                "policy_holder",
                holder.state_mode,
                holder.state_anchored,
                holder.minimum_version > 0,
            )
        )
    ledger = config.approval_ledger
    if ledger is not None and ledger.durable_state:
        facts.append(
            DurableStateFacts("approval_ledger", ledger.state_mode, ledger.state_anchored, False)
        )
    guard = _replay_guard_of(config)
    if guard is not None and guard.durable is True:
        facts.append(
            DurableStateFacts(
                "replay_guard",
                getattr(guard, "state_mode", None),
                getattr(guard, "state_anchored", False) is True,
                False,
            )
        )
    return tuple(facts)


def _validate_state_durability(config: SecurityConfig) -> None:
    facts = durable_state_facts(config)
    uncovered = [fact for fact in facts if not fact.has_rollback_floor]
    if config.allow_unanchored_state and not facts:
        fail("allow_unanchored_state", "has no effect without durable state")
    if config.allow_unanchored_state and not uncovered:
        fail("allow_unanchored_state", "contradicts state that already has a rollback floor")
    if config.posture is not SecurityPosture.SECURE:
        return
    for fact in facts:
        if fact.mode is None:
            fail(
                fact.name,
                "durable state must be opened with state_mode bootstrap or restore so that a "
                "missing or empty log is never mistaken for a first run",
            )
    if uncovered and not config.allow_unanchored_state:
        fail(
            uncovered[0].name,
            "durable state has no rollback floor; configure minimum_version (policy log) or "
            "an external tail anchor on the log, or set allow_unanchored_state explicitly",
        )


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


def _validate_signing(
    config: SecurityConfig, *, receipts_in_use: bool, labels_in_use: bool
) -> None:
    paths = [
        path
        for path, in_use in (
            (receipt_signing(config), receipts_in_use),
            (label_signing(config), labels_in_use),
        )
        if in_use
    ]
    for path in paths:
        _validate_signing_path(config, path)
    if config.allow_development_keys and paths and not any(p.uses_development_key for p in paths):
        fail(
            "allow_development_keys",
            "contradicts the key or signer supplied for every signing path in use",
        )


def _validate_signing_path(config: SecurityConfig, path: SigningPath) -> None:
    name = path.name
    if (path.signer is None) != (path.verifier is None):
        missing = f"{name}_signer" if path.signer is None else f"{name}_verifier"
        fail(missing, "must be supplied together with its counterpart")
    secure = config.posture is SecurityPosture.SECURE
    if path.verifier is not None:
        _validate_verifier_path(path, secure=secure)
    elif path.key is None:
        _validate_keyless_path(config, path, secure=secure)
    else:
        _validate_key_path(path, secure=secure)


def _validate_verifier_path(path: SigningPath, *, secure: bool) -> None:
    name = path.name
    if path.key is not None:
        fail(f"{name}_key", f"contradicts the supplied {name}_signer and {name}_verifier")
    if path.allow_symmetric:
        fail(path.symmetric_opt_out, f"contradicts the supplied {name}_verifier")
    if secure and is_symmetric(path.verifier):
        fail(
            f"{name}_verifier",
            "is symmetric or does not declare itself asymmetric; a verifier that can "
            f"also sign lets its holder forge {path.plural}",
        )


def _validate_keyless_path(config: SecurityConfig, path: SigningPath, *, secure: bool) -> None:
    name = path.name
    if path.allow_symmetric:
        fail(f"{name}_key", f"is required with {path.symmetric_opt_out}")
    if secure:
        fail(
            f"{name}_signer",
            f"an asymmetric {name}_signer and {name}_verifier are required in the secure "
            f"posture; a symmetric {name}_key needs {path.symmetric_opt_out}",
        )
    if not config.allow_development_keys:
        fail(f"{name}_key", f"supply {name}_key or set allow_development_keys=True explicitly")


def _validate_key_path(path: SigningPath, *, secure: bool) -> None:
    name = path.name
    if secure and not path.allow_symmetric:
        fail(
            f"{name}_key",
            f"is a symmetric key whose holder can forge {path.plural}; supply {name}_signer and "
            f"{name}_verifier or set {path.symmetric_opt_out}=True explicitly",
        )
    if not isinstance(path.key, bytes) or len(path.key) < MIN_SIGNING_KEY_BYTES:
        fail(f"{name}_key", f"must be at least {MIN_SIGNING_KEY_BYTES} bytes")
    if path.key == path.development_key:
        fail(f"{name}_key", "is the publicly known development key")


def _validate_exemptions(config: SecurityConfig) -> None:
    if config.posture is SecurityPosture.SECURE:
        if config.allow_static_policy:
            fail("allow_static_policy", "is only permitted with posture=development")
        if config.allow_unsealed_release:
            fail("allow_unsealed_release", "is only permitted with posture=development")
        if config.allow_development_keys:
            fail("allow_development_keys", "is only permitted with posture=development")
        if config.allow_unenforced_release:
            fail("allow_unenforced_release", "is only permitted with posture=development")


def _validate_policy(config: SecurityConfig, policy_layers: Sequence[PolicyLayer] | None) -> None:
    holder = config.policy_holder
    if holder is not None:
        _validate_bundle_policy(config, policy_layers)
        return
    if config.posture is SecurityPosture.SECURE:
        fail(
            "policy_holder",
            "is required in the secure posture; the policy bundle supplies the policy, "
            "the risk tiers and the execution guard",
        )
    if not config.allow_static_policy:
        fail("policy_holder", "is required unless allow_static_policy is set explicitly")
    if policy_layers is None:
        fail("policy_layers", "are required with allow_static_policy")
    for item, present in (
        ("principal_directory", config.principal_directory is not None),
        ("purposes", bool(config.purposes)),
        ("allowed_delegations", config.allowed_delegations is not None),
        ("delegation_proofs", config.delegation_proofs is not None),
    ):
        if present:
            fail(item, "has no effect without a policy bundle")


def _validate_bundle_policy(
    config: SecurityConfig, policy_layers: Sequence[PolicyLayer] | None
) -> None:
    if config.allow_static_policy:
        fail("allow_static_policy", "contradicts a configured policy_holder")
    if policy_layers is not None:
        fail("policy_layers", "must not be combined with a policy bundle; the bundle is the policy")
    if config.principal_directory is None:
        fail("principal_directory", "is required with a policy bundle")


def has_tool_routes(adapters: Mapping[Route, object]) -> bool:
    return any(route[0] is OperationKind.TOOL_CALL for route in adapters)


def _validate_journal(
    config: SecurityConfig, journal: EffectJournal | None, adapters: Mapping[Route, object]
) -> None:
    if journal is not None:
        _validate_given_journal(config, journal)
    elif has_tool_routes(adapters):
        _validate_volatility(config, volatile=True)


def _validate_given_journal(config: SecurityConfig, journal: EffectJournal) -> None:
    if not declares_durability(journal):
        fail(
            "effect_journal",
            f"{type(journal).__name__} must declare durable = True or False; a journal that "
            "does not say whether it survives a restart is not assumed to",
        )
    _validate_volatility(config, volatile=is_volatile(journal))


def _validate_volatility(config: SecurityConfig, *, volatile: bool) -> None:
    secure = config.posture is SecurityPosture.SECURE
    if volatile and secure and not config.allow_volatile_effect_journal:
        fail(
            "effect_journal",
            "a durable journal must be passed explicitly; an in-memory journal loses open "
            "effects on restart and needs allow_volatile_effect_journal",
        )
    if not volatile and config.allow_volatile_effect_journal:
        fail("allow_volatile_effect_journal", "contradicts the durable journal that was passed")


def _validate_approval(config: SecurityConfig, adapters: Mapping[Route, object]) -> None:
    ledger = config.approval_ledger
    if ledger is None:
        if config.approval_routes:
            fail("approval_ledger", "is required when approval_routes are declared")
        return
    required = {route for route in adapters if ledger.requirements.requires(route)}
    if not required and not config.approval_routes:
        fail("approval_ledger", "requires approval for none of the registered routes")
    for route in config.approval_routes:
        if route not in adapters:
            fail("approval_routes", f"{route} has no registered adapter")
        if not ledger.requirements.requires(route):
            fail("approval_routes", f"{route} is not required by the approval ledger")
    for route in required:
        if isinstance(adapters[route], ApprovedAdapter):
            fail("adapters", f"{route} is already wrapped by approved(); pass the raw adapter")


def _validate_environment(config: SecurityConfig, adapters: Mapping[Route, object]) -> None:
    declared = bool(config.environment_requirements)
    supplied = (
        config.environment_verifier is not None
        or config.environment_evidence is not None
        or config.environment_id is not None
    )
    if not declared:
        if supplied:
            fail("environment_requirements", "are required when environment evidence is supplied")
        return
    if config.environment_verifier is None:
        fail("environment_verifier", "is required when environment_requirements are declared")
    if config.environment_evidence is None:
        fail("environment_evidence", "is required when environment_requirements are declared")
    if not config.environment_id:
        fail("environment_id", "is required when environment_requirements are declared")
    for route, capabilities in environment_capabilities(config).items():
        if route not in adapters:
            fail("environment_requirements", f"{route} has no registered adapter")
        if not capabilities:
            fail("environment_requirements", f"{route} requires no capability and checks nothing")


def _validate_audit(config: SecurityConfig, audit: AuditEmitter | None) -> None:
    if config.posture is SecurityPosture.SECURE and (audit is None or not audit.recording):
        fail(
            "audit",
            "required in the secure posture; pass an AuditSink as Runtime.local(audit=...)",
        )


@dataclass(frozen=True)
class ReleaseBasis:
    policy: ReleasePolicy | None
    denial: str | None
    diagnostics: tuple[Diagnostic, ...] = ()


class FailClosedRule:
    def __init__(self, name: str, rule: Rule) -> None:
        self._name = name
        self._rule = rule

    def __call__(self, operation: Operation) -> str | None:
        try:
            return self._rule(operation)
        except Exception:  # noqa: BLE001 -- a check that raises reports the sink as unavailable
            return f"{self._name}_unavailable"


def release_basis_of(effective: EffectivePolicy, registry: AssuranceRegistry) -> ReleaseBasis:
    try:
        return ReleaseBasis(effective.release_policy(registry), None)
    except RegistryError:
        referenced = effective.required_dimensions.union(
            effective.revisable_dimensions,
            effective.human_review_dimensions,
            *(dimensions_of(node) for node in effective.requirements),
        )
        unknown = sorted(referenced - registry.known_dimensions())
        found = tuple(Diagnostic(UNKNOWN_DIMENSION, dimension) for dimension in unknown)
        return ReleaseBasis(None, RELEASE_POLICY_INVALID, found)


def _invalid_detail(basis: ReleaseBasis) -> str:
    unknown = [d.target for d in basis.diagnostics if d.code == UNKNOWN_DIMENSION]
    return f"unregistered dimensions {unknown}" if unknown else "invalid release policy"


class _HolderRelease:
    def __init__(self, holder: PolicyHolder, registry: AssuranceRegistry) -> None:
        self.holder = holder
        self._registry = registry

    def problem(self, bundle: PolicyBundle) -> str | None:
        basis = release_basis_of(bundle.effective_policy(), self._registry)
        return None if basis.denial is None else _invalid_detail(basis)

    def basis(self) -> ReleaseBasis:
        return self.state()[1]

    def state(self) -> tuple[str | None, ReleaseBasis]:
        # Why: one view, so the denial, the policy and the version label describe the same bundle.
        view = self.holder.view()
        denial = view.denial_reason(RELEASE_ROUTE)
        if denial is not None:
            return view.label, ReleaseBasis(None, denial)
        effective = view.effective_policy()
        if effective is None:
            return view.label, ReleaseBasis(None, RefusalReason.NO_POLICY_BUNDLE)
        return view.label, release_basis_of(effective, self._registry)


class _StaticRelease:
    def __init__(self, effective: EffectivePolicy, registry: AssuranceRegistry) -> None:
        self._effective = effective
        self._basis = ReleaseBasis(effective.release_policy(registry), None)

    def basis(self) -> ReleaseBasis:
        return self._basis

    def state(self) -> tuple[str | None, ReleaseBasis]:
        return None, self._basis

    def permission_denial(self, permission: Permission) -> str | None:
        return None if self._effective.permits(permission) else RefusalReason.POLICY_DENIED


def _release_source(
    config: SecurityConfig,
    registry: AssuranceRegistry,
    policy_layers: Sequence[PolicyLayer] | None,
) -> _HolderRelease | _StaticRelease:
    holder = config.policy_holder
    if holder is None:
        if policy_layers is None:
            fail("policy_layers", "are required without a policy_holder")
        return _StaticRelease(combine(list(policy_layers)), registry)
    release = _HolderRelease(holder, registry)
    current = release.basis()
    if current.denial == RELEASE_POLICY_INVALID:
        fail("policy_holder", f"the current bundle references {_invalid_detail(current)}")
    return release


def unavailable_release_policy() -> ReleasePolicy:
    return ReleasePolicy(required_dimensions=frozenset({UNAVAILABLE_DIMENSION}))


@dataclass(frozen=True)
class InformationFlowDeclaration:
    destinations_declared: bool
    unlabeled_sources: tuple[Route, ...]


def _validate_information_flow(
    config: SecurityConfig,
    adapters: Mapping[Route, object],
    destinations: Mapping[str, object] | None,
    source_labels: Mapping[Route, object] | None,
) -> InformationFlowDeclaration:
    labels = source_labels or {}
    declared = bool(destinations)
    for route in labels:
        if route not in adapters:
            fail("source_labels", f"{route} is not a registered route")
    if labels and not declared:
        fail("source_labels", "have no effect without destinations that enforce them")
    unlabeled = tuple(
        route for route in adapters if route[0] not in DISCLOSURE_KINDS and route not in labels
    )
    if not declared:
        if config.allow_unlabeled_sources:
            fail("allow_unlabeled_sources", "has no effect without destinations")
        return InformationFlowDeclaration(False, ())
    if unlabeled and not config.allow_unlabeled_sources:
        if config.posture is SecurityPosture.SECURE:
            fail(
                "source_labels",
                f"no label for source routes {sorted(unlabeled)}; label them (PUBLIC is "
                "allowed) or set allow_unlabeled_sources explicitly",
            )
    if config.allow_unlabeled_sources and not unlabeled:
        fail("allow_unlabeled_sources", "has no effect because every source route is labeled")
    return InformationFlowDeclaration(True, unlabeled)


class ClosedEffectJournal:
    durable = False

    def begin(self, effect_id: str, meta: object) -> None:
        raise JournalUnavailable(
            f"{MODULE}: effect_journal: not in use; no tool routes were registered, "
            "so no journal was configured; pass a durable journal to run tool calls"
        )

    def append(self, effect_id: str, state: object) -> None:
        self.begin(effect_id, None)

    def state_of(self, effect_id: str) -> None:
        return None

    def meta_of(self, effect_id: str) -> NoReturn:
        raise KeyError(effect_id)

    def history(self, effect_id: str) -> tuple[()]:
        return ()

    def unfinished(self) -> tuple[()]:
        return ()


@dataclass(frozen=True)
class ProtectionFacts:
    posture: SecurityPosture
    policy_phase: BundlePhase | None
    policy_label: str | None
    pending_revocations: frozenset[tuple[str, int]]
    bundle_attached: bool
    allowed_delegations_declared: bool
    delegation_proofs_declared: bool
    allow_unsigned_delegation_chains: bool
    approval_enforced: bool
    environment_enforced: bool
    receipts_in_use: bool
    require_sealed: bool
    policy_requires_assurance: bool
    labels_in_use: bool
    journal_in_use: bool
    volatile_journal: bool
    receipt_signing: SigningPath
    label_signing: SigningPath
    information_flow: InformationFlowDeclaration
    durable_state: tuple[DurableStateFacts, ...]
    replay_guard_durable: bool
    audit_recording: bool
    audit_write_failures: bool
    audit_fail_closed: bool
    release_enforced: bool = True
    directory_isolates_tenants: bool = False
    granted_permissions: frozenset[Permission] | None = None
    audit_principals_fingerprinted: bool = False
    released_returns_checked: bool = False


class SecurityAssembly:
    def __init__(
        self,
        config: SecurityConfig,
        *,
        registry: AssuranceRegistry,
        policy_layers: Sequence[PolicyLayer] | None,
        journal: EffectJournal | None,
        adapters: Mapping[Route, object],
        has_verifiers: bool,
        destinations: Mapping[str, object] | None = None,
        declassifiers: Mapping[str, object] | None = None,
        source_labels: Mapping[Route, object] | None = None,
        audit: AuditEmitter | None = None,
    ) -> None:
        _validate_declarations(config, adapters, policy_layers, journal)
        _warn_of_development_risk(config)
        self._release = _release_source(config, registry, policy_layers)
        self._labels_in_use = bool(destinations or declassifiers or source_labels)
        self._receipts_in_use = has_verifiers or self.policy_requires_assurance()
        _validate_signing(
            config, receipts_in_use=self._receipts_in_use, labels_in_use=self._labels_in_use
        )
        self._information_flow_declaration = _validate_information_flow(
            config, adapters, destinations, source_labels
        )
        _validate_audit(config, audit)
        self._audit = audit
        self._config = config
        self._holder = config.policy_holder
        self._ledger = config.approval_ledger
        self._environment = environment_capabilities(config)
        self.journal: EffectJournal = (
            journal
            if journal is not None
            else (InMemoryJournal() if has_tool_routes(adapters) else ClosedEffectJournal())
        )

    @property
    def receipts_in_use(self) -> bool:
        return self._receipts_in_use

    @property
    def labels_in_use(self) -> bool:
        return self._labels_in_use

    def policy_requires_assurance(self) -> bool:
        policy = self._release.basis().policy
        return policy is not None and bool(policy.referenced_dimensions)

    @property
    def posture(self) -> SecurityPosture:
        return self._config.posture

    @property
    def require_sealed(self) -> bool:
        return self._receipts_in_use and not self._config.allow_unsealed_release

    @property
    def receipt_signing(self) -> SigningPath:
        return receipt_signing(self._config)

    @property
    def label_signing(self) -> SigningPath:
        return label_signing(self._config)

    @property
    def volatile_journal(self) -> bool:
        return self.journal_in_use and is_volatile(self.journal)

    @property
    def journal_in_use(self) -> bool:
        return not isinstance(self.journal, ClosedEffectJournal)

    def release_basis(self) -> ReleaseBasis:
        return self._release.basis()

    def policy_label(self) -> str | None:
        """The policy holder's version label, or None when the policy is static layers."""
        return None if self._holder is None else self._holder.policy_version

    def release_state(self) -> tuple[str | None, ReleaseBasis]:
        """The policy version label (None without a holder) and the basis, read together."""
        return self._release.state()

    def permission_denial(self, operation: Operation) -> str | None:
        """Why the kernel's permission rule refuses the operation, or None."""
        if isinstance(self._release, _StaticRelease):
            return self._release.permission_denial(Permission(operation.resource, operation.action))
        return self._permission_rule(self._release.holder)(operation)

    def _permission_rule(self, holder: PolicyHolder) -> Rule:
        config = self._config
        if config.principal_directory is None:
            fail("principal_directory", "is required with a policy bundle")
        permission = BundlePermissionRule(
            holder,
            config.principal_directory,
            config.purposes,
            config.allowed_delegations,
            delegation_proofs=config.delegation_proofs,
        )
        return FailClosedRule("permission_rule", permission)

    def rules(self) -> tuple[Rule, ...]:
        rules: list[Rule] = []
        if self._holder is not None:
            permission = self._permission_rule(self._holder)
            rules.append(FailClosedRule("bundle_rule", BundleRule(self._holder)))
            rules.append(permission)
        if self._environment:
            rules.append(FailClosedRule("environment_rule", self._environment_rule()))
        if self._ledger is not None:
            rules.append(FailClosedRule("approval_rule", ApprovalRule(self._ledger)))
        return tuple(rules)

    def guards(self) -> tuple[ExecutionGuard, ...]:
        return (self._environment_rule(),) if self._environment else ()

    def protect(self, route: Route, adapter: Adapter) -> Adapter:
        ledger = self._ledger
        if ledger is not None and ledger.requirements.requires(route):
            hook = None if self._audit is None else self._audit.consumption_hook
            return approved(adapter, ledger, route, hook)
        return adapter

    def bind(self, kernel: Kernel) -> None:
        if self._holder is not None:
            if isinstance(self._release, _HolderRelease):
                self._holder.add_validator(self._release.problem)
            self._holder.attach(kernel)
            if self._ledger is not None:
                self._holder.attach(self._ledger)
        if self._audit is not None:
            if self._holder is not None:
                self._holder.attach(self._audit)
            kernel.add_execution_guard(self._audit.execution_guard)

    def protection_facts(self) -> ProtectionFacts:
        holder = self._holder
        audit = self._audit
        config = self._config
        return ProtectionFacts(
            posture=config.posture,
            policy_phase=None if holder is None else holder.phase(),
            policy_label=None if holder is None else holder.policy_version,
            pending_revocations=frozenset() if holder is None else holder.pending_revocations,
            bundle_attached=holder is not None,
            allowed_delegations_declared=config.allowed_delegations is not None,
            delegation_proofs_declared=config.delegation_proofs is not None,
            allow_unsigned_delegation_chains=config.allow_unsigned_delegation_chains,
            approval_enforced=self._ledger is not None,
            environment_enforced=bool(self._environment),
            receipts_in_use=self._receipts_in_use,
            require_sealed=self.require_sealed,
            policy_requires_assurance=self.policy_requires_assurance(),
            labels_in_use=self._labels_in_use,
            journal_in_use=self.journal_in_use,
            volatile_journal=self.volatile_journal,
            receipt_signing=self.receipt_signing,
            label_signing=self.label_signing,
            information_flow=self._information_flow_declaration,
            durable_state=durable_state_facts(config),
            replay_guard_durable=_replay_guard_is_durable(config),
            audit_recording=audit is not None and audit.recording,
            audit_write_failures=audit is not None and bool(audit.write_failures),
            audit_fail_closed=audit is not None and audit.fail_closed,
            release_enforced=self.release_enforced,
            directory_isolates_tenants=(
                config.principal_directory is not None
                and isolates_tenants(config.principal_directory)
            ),
            granted_permissions=granted_permissions(config.principal_directory),
            audit_principals_fingerprinted=config.audit_principal_key is not None,
        )

    @property
    def release_enforced(self) -> bool:
        return not self._config.allow_unenforced_release

    def _environment_rule(self) -> EnvironmentRule:
        config = self._config
        if (
            config.environment_verifier is None
            or config.environment_evidence is None
            or config.environment_id is None
        ):
            fail("environment", "verifier, evidence and id are required for the environment rule")
        return EnvironmentRule(
            config.environment_verifier,
            config.environment_evidence,
            config.environment_id,
            self._environment,
        )


__all__ = [
    "ClosedEffectJournal",
    "DISCLOSURE_KINDS",
    "ENVIRONMENT_VARIABLE",
    "EffectKeyRequired",
    "MIN_SIGNING_KEY_BYTES",
    "OUTBOUND_SOURCE_KINDS",
    "PRODUCTION",
    "Protection",
    "ProtectionFacts",
    "ProtectionState",
    "ProtectionStatus",
    "RELEASE_POLICY_INVALID",
    "ReleaseBasis",
    "SecurityAssembly",
    "SecurityConfig",
    "SecurityConfigurationError",
    "SecurityPosture",
    "SecurityReport",
    "SigningPath",
    "production_environment",
    "require_secure_posture",
    "unavailable_release_policy",
    "validate_settings",
]
