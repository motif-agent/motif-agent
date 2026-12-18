import os
import sys
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from motif.agent.core.effects.journal import EffectJournal, JournalContractError, journal_traits
from motif.agent.core.mediation.authorization import ApprovedAdapter
from motif.agent.core.mediation.kernel import OperationKind, Route
from motif.agent.core.mediation.principal import ReplayGuard
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.signing import is_symmetric
from motif.agent.core.state_log import StateMode
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.errors import SdkWarning
from motif.agent.sdk.security.config import (
    ENVIRONMENT_VARIABLE,
    MIN_SIGNING_KEY_BYTES,
    PRODUCTION,
    SecurityConfig,
    SecurityPosture,
    SigningPath,
    environment_capabilities,
    fail,
    label_signing,
    production_environment,
    receipt_signing,
)

MODULE = "sdk/security/validation.py"

DISCLOSURE_KINDS = frozenset(
    {
        OperationKind.MODEL_CALL,
        OperationKind.SERVICE_CALL,
        OperationKind.STATE_WRITE,
        OperationKind.RELEASE,
    }
)

PRODUCTION_ALIASES = frozenset({"prod", "prd", "live"})

DECLARED_NON_PRODUCTION = frozenset({"development", "dev", "local", "test", "testing", "ci"})

SERVER_LAUNCHERS = frozenset({"gunicorn", "uvicorn", "hypercorn", "daphne", "granian"})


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


def warn_of_development_risk(config: "SecurityConfig") -> None:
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


def refuse_development_in_production(config: "SecurityConfig") -> None:
    if config.posture is SecurityPosture.DEVELOPMENT and production_environment():
        fail(
            MODULE,
            "posture",
            f"{ENVIRONMENT_VARIABLE}={PRODUCTION} does not allow the DEVELOPMENT posture "
            "(App.development, Runtime.development, SecurityConfig.development, OutputGate "
            "without runtime=); build a SECURE runtime with App.secure(...) or "
            "Runtime.local(security=SecurityConfig(...)) and pass it to OutputGate(runtime=...)",
        )


def validate_settings(config: SecurityConfig, *, journal: EffectJournal | None = None) -> None:
    """The checks that need the configuration and journal alone, so an App runs them when built."""
    refuse_development_in_production(config)
    if journal is not None:
        _validate_given_journal(config, journal)
    _validate_exemptions(config)
    _validate_delegation(config)
    _validate_replay_guard(config)
    _validate_state_durability(config)
    _validate_audit_principal_key(config)


def validate_declarations(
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
        fail(MODULE, "audit_principal_key", f"must be at least {MIN_SIGNING_KEY_BYTES} bytes")


def _validate_delegation(config: SecurityConfig) -> None:
    proofs = config.delegation_proofs
    if proofs is not None and config.allow_unsigned_delegation_chains:
        fail(
            MODULE,
            "allow_unsigned_delegation_chains",
            "contradicts the configured delegation_proofs",
        )
    if proofs is None and config.allowed_delegations is not None:
        if not config.allow_unsigned_delegation_chains:
            fail(
                MODULE,
                "delegation_proofs",
                "are required with allowed_delegations; unsigned chains are self-asserted "
                "and need allow_unsigned_delegation_chains set explicitly",
            )
    if config.allow_unsigned_delegation_chains and config.allowed_delegations is None:
        fail(
            MODULE, "allow_unsigned_delegation_chains", "has no effect without allowed_delegations"
        )


def replay_guard_of(config: SecurityConfig) -> ReplayGuard | None:
    proofs = config.delegation_proofs
    return None if proofs is None else proofs.replay_guard


def replay_guard_is_durable(config: SecurityConfig) -> bool:
    guard = replay_guard_of(config)
    return guard is not None and guard.durable is True


def _validate_replay_guard(config: SecurityConfig) -> None:
    if config.delegation_proofs is None:
        if config.allow_volatile_replay_guard:
            fail(MODULE, "allow_volatile_replay_guard", "has no effect without delegation_proofs")
        return
    durable = replay_guard_is_durable(config)
    if durable and config.allow_volatile_replay_guard:
        fail(MODULE, "allow_volatile_replay_guard", "contradicts the durable replay guard")
    if config.posture is SecurityPosture.SECURE and not durable:
        if not config.allow_volatile_replay_guard:
            fail(
                MODULE,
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
    guard = replay_guard_of(config)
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
        fail(MODULE, "allow_unanchored_state", "has no effect without durable state")
    if config.allow_unanchored_state and not uncovered:
        fail(
            MODULE, "allow_unanchored_state", "contradicts state that already has a rollback floor"
        )
    if config.posture is not SecurityPosture.SECURE:
        return
    for fact in facts:
        if fact.mode is None:
            fail(
                MODULE,
                fact.name,
                "durable state must be opened with state_mode bootstrap or restore so that a "
                "missing or empty log is never mistaken for a first run",
            )
    if uncovered and not config.allow_unanchored_state:
        fail(
            MODULE,
            uncovered[0].name,
            "durable state has no rollback floor; configure minimum_version (policy log) or "
            "an external tail anchor on the log, or set allow_unanchored_state explicitly",
        )


def validate_signing(config: SecurityConfig, *, receipts_in_use: bool, labels_in_use: bool) -> None:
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
            MODULE,
            "allow_development_keys",
            "contradicts the key or signer supplied for every signing path in use",
        )


def _validate_signing_path(config: SecurityConfig, path: SigningPath) -> None:
    name = path.name
    if (path.signer is None) != (path.verifier is None):
        missing = f"{name}_signer" if path.signer is None else f"{name}_verifier"
        fail(MODULE, missing, "must be supplied together with its counterpart")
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
        fail(MODULE, f"{name}_key", f"contradicts the supplied {name}_signer and {name}_verifier")
    if path.allow_symmetric:
        fail(MODULE, path.symmetric_opt_out, f"contradicts the supplied {name}_verifier")
    if secure and is_symmetric(path.verifier):
        fail(
            MODULE,
            f"{name}_verifier",
            "is symmetric or does not declare itself asymmetric; a verifier that can "
            f"also sign lets its holder forge {path.plural}",
        )


def _validate_keyless_path(config: SecurityConfig, path: SigningPath, *, secure: bool) -> None:
    name = path.name
    if path.allow_symmetric:
        fail(MODULE, f"{name}_key", f"is required with {path.symmetric_opt_out}")
    if secure:
        fail(
            MODULE,
            f"{name}_signer",
            f"an asymmetric {name}_signer and {name}_verifier are required in the secure "
            f"posture; a symmetric {name}_key needs {path.symmetric_opt_out}",
        )
    if not config.allow_development_keys:
        fail(
            MODULE,
            f"{name}_key",
            f"supply {name}_key or set allow_development_keys=True explicitly",
        )


def _validate_key_path(path: SigningPath, *, secure: bool) -> None:
    name = path.name
    if secure and not path.allow_symmetric:
        fail(
            MODULE,
            f"{name}_key",
            f"is a symmetric key whose holder can forge {path.plural}; supply {name}_signer and "
            f"{name}_verifier or set {path.symmetric_opt_out}=True explicitly",
        )
    if not isinstance(path.key, bytes) or len(path.key) < MIN_SIGNING_KEY_BYTES:
        fail(MODULE, f"{name}_key", f"must be at least {MIN_SIGNING_KEY_BYTES} bytes")
    if path.key == path.development_key:
        fail(MODULE, f"{name}_key", "is the publicly known development key")


def _validate_exemptions(config: SecurityConfig) -> None:
    if config.posture is SecurityPosture.SECURE:
        if config.allow_static_policy:
            fail(MODULE, "allow_static_policy", "is only permitted with posture=development")
        if config.allow_unsealed_release:
            fail(MODULE, "allow_unsealed_release", "is only permitted with posture=development")
        if config.allow_development_keys:
            fail(MODULE, "allow_development_keys", "is only permitted with posture=development")
        if config.allow_unenforced_release:
            fail(MODULE, "allow_unenforced_release", "is only permitted with posture=development")


def _validate_policy(config: SecurityConfig, policy_layers: Sequence[PolicyLayer] | None) -> None:
    holder = config.policy_holder
    if holder is not None:
        _validate_bundle_policy(config, policy_layers)
        return
    if config.posture is SecurityPosture.SECURE:
        fail(
            MODULE,
            "policy_holder",
            "is required in the secure posture; the policy bundle supplies the policy, "
            "the risk tiers and the execution guard",
        )
    if not config.allow_static_policy:
        fail(MODULE, "policy_holder", "is required unless allow_static_policy is set explicitly")
    if policy_layers is None:
        fail(MODULE, "policy_layers", "are required with allow_static_policy")
    for item, present in (
        ("principal_directory", config.principal_directory is not None),
        ("purposes", bool(config.purposes)),
        ("allowed_delegations", config.allowed_delegations is not None),
        ("delegation_proofs", config.delegation_proofs is not None),
    ):
        if present:
            fail(MODULE, item, "has no effect without a policy bundle")


def _validate_bundle_policy(
    config: SecurityConfig, policy_layers: Sequence[PolicyLayer] | None
) -> None:
    if config.allow_static_policy:
        fail(MODULE, "allow_static_policy", "contradicts a configured policy_holder")
    if policy_layers is not None:
        fail(
            MODULE,
            "policy_layers",
            "must not be combined with a policy bundle; the bundle is the policy",
        )
    if config.principal_directory is None:
        fail(MODULE, "principal_directory", "is required with a policy bundle")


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
    if getattr(journal, "durable", None) is None:
        fail(
            MODULE,
            "effect_journal",
            f"{type(journal).__name__} must declare durable = True or False; a journal that "
            "does not say whether it survives a restart is not assumed to",
        )
    try:
        traits = journal_traits(journal)
    except JournalContractError as error:
        fail(MODULE, "effect_journal", str(error))
    _validate_volatility(config, volatile=not traits.durable)


def _validate_volatility(config: SecurityConfig, *, volatile: bool) -> None:
    secure = config.posture is SecurityPosture.SECURE
    if volatile and secure and not config.allow_volatile_effect_journal:
        fail(
            MODULE,
            "effect_journal",
            "a durable journal must be passed explicitly; an in-memory journal loses open "
            "effects on restart and needs allow_volatile_effect_journal",
        )
    if not volatile and config.allow_volatile_effect_journal:
        fail(
            MODULE,
            "allow_volatile_effect_journal",
            "contradicts the durable journal that was passed",
        )


def _validate_approval(config: SecurityConfig, adapters: Mapping[Route, object]) -> None:
    ledger = config.approval_ledger
    if ledger is None:
        if config.approval_routes:
            fail(MODULE, "approval_ledger", "is required when approval_routes are declared")
        return
    required = {route for route in adapters if ledger.requirements.requires(route)}
    if not required and not config.approval_routes:
        fail(MODULE, "approval_ledger", "requires approval for none of the registered routes")
    for route in config.approval_routes:
        if route not in adapters:
            fail(MODULE, "approval_routes", f"{route} has no registered adapter")
        if not ledger.requirements.requires(route):
            fail(MODULE, "approval_routes", f"{route} is not required by the approval ledger")
    for route in required:
        if isinstance(adapters[route], ApprovedAdapter):
            fail(
                MODULE,
                "adapters",
                f"{route} is already wrapped by approved(); pass the raw adapter",
            )


def _validate_environment(config: SecurityConfig, adapters: Mapping[Route, object]) -> None:
    declared = bool(config.environment_requirements)
    supplied = (
        config.environment_verifier is not None
        or config.environment_evidence is not None
        or config.environment_id is not None
    )
    if not declared:
        if supplied:
            fail(
                MODULE,
                "environment_requirements",
                "are required when environment evidence is supplied",
            )
        return
    if config.environment_verifier is None:
        fail(
            MODULE, "environment_verifier", "is required when environment_requirements are declared"
        )
    if config.environment_evidence is None:
        fail(
            MODULE, "environment_evidence", "is required when environment_requirements are declared"
        )
    if not config.environment_id:
        fail(MODULE, "environment_id", "is required when environment_requirements are declared")
    for route, capabilities in environment_capabilities(config).items():
        if route not in adapters:
            fail(MODULE, "environment_requirements", f"{route} has no registered adapter")
        if not capabilities:
            fail(
                MODULE,
                "environment_requirements",
                f"{route} requires no capability and checks nothing",
            )


def validate_audit(config: SecurityConfig, audit: AuditEmitter | None) -> None:
    if config.posture is SecurityPosture.SECURE and (audit is None or not audit.recording):
        fail(
            MODULE,
            "audit",
            "required in the secure posture; pass an AuditSink as Runtime.local(audit=...)",
        )


@dataclass(frozen=True)
class InformationFlowDeclaration:
    destinations_declared: bool
    unlabeled_sources: tuple[Route, ...]


def validate_information_flow(
    config: SecurityConfig,
    adapters: Mapping[Route, object],
    destinations: Mapping[str, object] | None,
    source_labels: Mapping[Route, object] | None,
) -> InformationFlowDeclaration:
    labels = source_labels or {}
    declared = bool(destinations)
    for route in labels:
        if route not in adapters:
            fail(MODULE, "source_labels", f"{route} is not a registered route")
    if labels and not declared:
        fail(MODULE, "source_labels", "have no effect without destinations that enforce them")
    unlabeled = tuple(
        route for route in adapters if route[0] not in DISCLOSURE_KINDS and route not in labels
    )
    if not declared:
        if config.allow_unlabeled_sources:
            fail(MODULE, "allow_unlabeled_sources", "has no effect without destinations")
        return InformationFlowDeclaration(False, ())
    if unlabeled and not config.allow_unlabeled_sources:
        if config.posture is SecurityPosture.SECURE:
            fail(
                MODULE,
                "source_labels",
                f"no label for source routes {sorted(unlabeled)}; label them (PUBLIC is "
                "allowed) or set allow_unlabeled_sources explicitly",
            )
    if config.allow_unlabeled_sources and not unlabeled:
        fail(
            MODULE, "allow_unlabeled_sources", "has no effect because every source route is labeled"
        )
    return InformationFlowDeclaration(True, unlabeled)


__all__ = ["DISCLOSURE_KINDS", "validate_settings"]
