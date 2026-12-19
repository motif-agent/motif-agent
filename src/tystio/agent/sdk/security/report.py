from tystio.agent.kernel.policy.view import BundlePhase
from tystio.agent.kernel.signing import is_symmetric
from tystio.agent.sdk.security.assembly import ProtectionFacts
from tystio.agent.sdk.security.config import (
    Protection,
    ProtectionState,
    ProtectionStatus,
    SecurityReport,
    SigningPath,
)

DENYING_PHASES = frozenset({BundlePhase.NONE, BundlePhase.EXPIRED, BundlePhase.REVOKED})
NO_REQUIREMENT = "no requirement declared"
RECEIPTS_UNUSED = (
    "receipts are not in use: no verifiers are registered and the policy requires no "
    "assurance, so no receipt can be issued or trusted"
)


def build_security_report(facts: ProtectionFacts) -> SecurityReport:
    return SecurityReport(
        facts.posture,
        _protection_states(facts),
        facts.policy_phase,
        facts.policy_label,
        facts.policy_phase in DENYING_PHASES,
        facts.pending_revocations,
        facts.granted_permissions,
    )


def _protection_states(facts: ProtectionFacts) -> tuple[ProtectionState, ...]:
    bundle = facts.bundle_attached
    absent = "static policy layers are used without a policy bundle"
    phase = facts.policy_phase
    denial = f"; bundle phase {phase} denies every operation" if phase in DENYING_PHASES else ""
    return (
        _gated(
            Protection.POLICY_BUNDLE,
            enabled=bundle,
            active_detail=f"bundle attached{denial}",
            disabled_detail=absent,
        ),
        _gated(
            Protection.RISK_TIERING,
            enabled=bundle,
            active_detail="unclassified routes are high risk",
            disabled_detail=absent,
        ),
        _gated(
            Protection.EXECUTION_GUARD,
            enabled=bundle,
            active_detail="bundle guard runs at execute time",
            disabled_detail=absent,
        ),
        _gated(
            Protection.PERMISSION_POLICY,
            enabled=bundle,
            active_detail=_permission_detail(facts),
            disabled_detail=absent,
        ),
        _gated(
            Protection.DELEGATION_CONTROL,
            enabled=bundle,
            active_detail=_delegation_detail(facts),
            disabled_detail=absent,
        ),
        _signed_delegation(facts),
        _sealed_release(facts),
        _optional(
            Protection.APPROVAL,
            enabled=facts.approval_enforced,
            active_detail="approval ledger enforced",
        ),
        _optional(
            Protection.ENVIRONMENT_EVIDENCE,
            enabled=facts.environment_enforced,
            active_detail="evidence enforced",
        ),
        _effect_journal(facts),
        _receipt_key_secrecy(facts),
        _receipt_asymmetric(facts),
        _replay_guard_state(facts),
        _rollback_floor(facts),
        _label_asymmetric(facts),
        _information_flow(facts),
        _audit_state(facts),
        _gated(
            Protection.RELEASE_ENFORCEMENT,
            enabled=facts.release_enforced,
            active_detail="release decisions are enforced",
            disabled_detail=(
                "allow_unenforced_release is set: a verification shortfall is recorded but the "
                "value is released"
            ),
        ),
        _gated(
            Protection.RELEASED_RETURNS,
            enabled=facts.released_returns_checked,
            active_detail="agents return only what ctx.release decided in the run",
            disabled_detail=(
                "require_released_returns is off: an agent may return a value no release decided"
            ),
        ),
    )


def _audit_state(facts: ProtectionFacts) -> ProtectionState:
    if not facts.audit_recording:
        return ProtectionState(
            Protection.AUDIT,
            ProtectionStatus.NOT_DECLARED,
            "no audit sink configured: audit events are not recorded",
        )
    if not facts.audit_write_failures:
        return ProtectionState(
            Protection.AUDIT,
            ProtectionStatus.ACTIVE,
            f"audit events are appended to the configured sink; {_principal_detail(facts)}",
        )
    if facts.audit_fail_closed:
        return ProtectionState(
            Protection.AUDIT,
            ProtectionStatus.ACTIVE,
            "audit_write_failed: every step whose record failed was refused or raised "
            "to its caller",
        )
    return ProtectionState(
        Protection.AUDIT,
        ProtectionStatus.DISABLED,
        "audit_write_failed: the development posture continued without the record",
    )


def _principal_detail(facts: ProtectionFacts) -> str:
    if facts.audit_principals_fingerprinted:
        return "requester ids are recorded as keyed fingerprints"
    return "requester ids are recorded as given (set audit_principal_key to fingerprint them)"


def _permission_detail(facts: ProtectionFacts) -> str:
    granted = facts.granted_permissions
    count = "" if granted is None else f"; the directory grants {len(granted)} routes in all"
    if facts.directory_isolates_tenants:
        return (
            "bundle policy and directory enforced; tenant isolation enforced by the "
            f"directory{count}"
        )
    return (
        "bundle policy and directory enforced; the directory does not declare tenant "
        "isolation (permissions_for with tenant_scoped = True), so tenant isolation is not "
        "enforced by the directory (single-tenant semantics: a user "
        "id holds the same grants in every tenant; use StaticDirectory(tenants=...) for "
        f"multi-tenant deployments){count}"
    )


def _delegation_detail(facts: ProtectionFacts) -> str:
    if facts.allowed_delegations_declared:
        return "chains are checked against the allowed delegations"
    if facts.delegation_proofs_declared:
        return "delegation chains are checked against signed proofs"
    return "delegation chains are rejected"


def _sealed_release(facts: ProtectionFacts) -> ProtectionState:
    if not facts.receipts_in_use:
        return ProtectionState(
            Protection.SEALED_RELEASE, ProtectionStatus.NOT_DECLARED, RECEIPTS_UNUSED
        )
    return _gated(
        Protection.SEALED_RELEASE,
        enabled=facts.require_sealed,
        active_detail="release requires a sealed receipt set",
        disabled_detail="allow_unsealed_release is set",
    )


def _effect_journal(facts: ProtectionFacts) -> ProtectionState:
    if not facts.journal_in_use:
        return ProtectionState(
            Protection.DURABLE_EFFECT_JOURNAL,
            ProtectionStatus.NOT_DECLARED,
            "effect journal is not in use: no tool routes are registered and ctx.call is closed",
        )
    return _gated(
        Protection.DURABLE_EFFECT_JOURNAL,
        enabled=not facts.volatile_journal,
        active_detail="effect journal is durable",
        disabled_detail="in-memory journal: open effects are lost on restart",
    )


def _receipt_key_secrecy(facts: ProtectionFacts) -> ProtectionState:
    if not facts.receipts_in_use:
        return ProtectionState(
            Protection.RECEIPT_KEY_SECRECY, ProtectionStatus.NOT_DECLARED, RECEIPTS_UNUSED
        )
    path = facts.receipt_signing
    if path.verifier is not None:
        return ProtectionState(
            Protection.RECEIPT_KEY_SECRECY,
            ProtectionStatus.NOT_DECLARED,
            "no symmetric receipt key is in use",
        )
    return _gated(
        Protection.RECEIPT_KEY_SECRECY,
        enabled=path.key is not None,
        active_detail="receipt signing key is supplied by the caller",
        disabled_detail="the development receipt key is public in the source code",
    )


def _information_flow(facts: ProtectionFacts) -> ProtectionState:
    declaration = facts.information_flow
    if not declaration.destinations_declared:
        return ProtectionState(
            Protection.INFORMATION_FLOW,
            ProtectionStatus.NOT_DECLARED,
            "no disclosure destinations declared: information flow is not controlled",
        )
    if declaration.unlabeled_sources:
        return ProtectionState(
            Protection.INFORMATION_FLOW,
            ProtectionStatus.DISABLED,
            "unlabeled source routes are accepted: data read through them is not tracked",
        )
    return ProtectionState(
        Protection.INFORMATION_FLOW,
        ProtectionStatus.ACTIVE,
        "every source route is labeled and disclosure destinations are enforced",
    )


def _rollback_floor(facts: ProtectionFacts) -> ProtectionState:
    durable_state = facts.durable_state
    uncovered = [fact.name for fact in durable_state if not fact.has_rollback_floor]
    if not durable_state:
        return ProtectionState(
            Protection.STATE_ROLLBACK_FLOOR,
            ProtectionStatus.NOT_DECLARED,
            "no durable state configured",
        )
    if uncovered:
        return ProtectionState(
            Protection.STATE_ROLLBACK_FLOOR,
            ProtectionStatus.DISABLED,
            f"no minimum version or tail anchor for: {', '.join(uncovered)}; deleting and "
            "recreating the log resets it undetected",
        )
    return ProtectionState(
        Protection.STATE_ROLLBACK_FLOOR,
        ProtectionStatus.ACTIVE,
        "durable state has a minimum version or an external tail anchor",
    )


def _replay_guard_state(facts: ProtectionFacts) -> ProtectionState:
    if not facts.delegation_proofs_declared:
        return ProtectionState(
            Protection.REPLAY_GUARD_DURABLE, ProtectionStatus.NOT_DECLARED, NO_REQUIREMENT
        )
    if facts.replay_guard_durable:
        return ProtectionState(
            Protection.REPLAY_GUARD_DURABLE,
            ProtectionStatus.ACTIVE,
            "consumed delegation proofs survive a restart",
        )
    return ProtectionState(
        Protection.REPLAY_GUARD_DURABLE,
        ProtectionStatus.DISABLED,
        "consumed delegation proofs are forgotten on restart or never tracked",
    )


def _asymmetry_state(protection: Protection, path: SigningPath) -> ProtectionState:
    verifier = path.verifier
    if verifier is not None and not is_symmetric(verifier):
        return ProtectionState(
            protection,
            ProtectionStatus.ACTIVE,
            f"{path.plural} are signed with a private key the verifying side does not hold",
        )
    if verifier is not None:
        detail = f"the configured {path.name} verifier is symmetric: its holder can forge "
    elif path.key is None:
        detail = f"the development {path.name} key is public: anyone can forge "
    else:
        detail = (
            f"{path.symmetric_opt_out}: the {path.name} key verifies and signs, so its holder "
            "can forge "
        )
    return ProtectionState(protection, ProtectionStatus.DISABLED, detail + path.plural)


def _receipt_asymmetric(facts: ProtectionFacts) -> ProtectionState:
    if facts.receipts_in_use:
        return _asymmetry_state(Protection.RECEIPT_ASYMMETRIC, facts.receipt_signing)
    if facts.policy_requires_assurance:
        return ProtectionState(
            Protection.RECEIPT_ASYMMETRIC,
            ProtectionStatus.DISABLED,
            "the current policy requires assurance but no verifiers or receipt keys "
            "are configured: releases that need assurance are withheld",
        )
    return ProtectionState(
        Protection.RECEIPT_ASYMMETRIC, ProtectionStatus.NOT_DECLARED, RECEIPTS_UNUSED
    )


def _label_asymmetric(facts: ProtectionFacts) -> ProtectionState:
    if facts.labels_in_use:
        return _asymmetry_state(Protection.LABEL_ASYMMETRIC, facts.label_signing)
    return ProtectionState(
        Protection.LABEL_ASYMMETRIC,
        ProtectionStatus.NOT_DECLARED,
        "labels are not in use: no destinations, declassifiers or source labels are "
        "declared, and every label path is closed",
    )


def _signed_delegation(facts: ProtectionFacts) -> ProtectionState:
    if facts.delegation_proofs_declared and facts.bundle_attached:
        return ProtectionState(
            Protection.SIGNED_DELEGATION,
            ProtectionStatus.ACTIVE,
            "delegation chains require verified signed proofs",
        )
    if facts.allow_unsigned_delegation_chains:
        return ProtectionState(
            Protection.SIGNED_DELEGATION,
            ProtectionStatus.DISABLED,
            "allow_unsigned_delegation_chains accepts self-asserted chains",
        )
    return ProtectionState(
        Protection.SIGNED_DELEGATION, ProtectionStatus.NOT_DECLARED, NO_REQUIREMENT
    )


def _gated(
    protection: Protection, *, enabled: bool, active_detail: str, disabled_detail: str
) -> ProtectionState:
    if enabled:
        return ProtectionState(protection, ProtectionStatus.ACTIVE, active_detail)
    return ProtectionState(protection, ProtectionStatus.DISABLED, disabled_detail)


def _optional(protection: Protection, *, enabled: bool, active_detail: str) -> ProtectionState:
    if enabled:
        return ProtectionState(protection, ProtectionStatus.ACTIVE, active_detail)
    return ProtectionState(protection, ProtectionStatus.NOT_DECLARED, NO_REQUIREMENT)


__all__ = [
    "build_security_report",
]
