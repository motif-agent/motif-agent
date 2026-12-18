from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import NoReturn

from motif.agent._internal.runtime.mediation import Kernel
from motif.agent._internal.runtime.policy.rules import BundlePermissionRule, BundleRule
from motif.agent.adapters.journal.memory import InMemoryJournal
from motif.agent.kernel.dimensions import AssuranceRegistry
from motif.agent.kernel.effects.errors import JournalUnavailable
from motif.agent.kernel.environment import EnvironmentRule
from motif.agent.kernel.operation import Adapter, ExecutionGuard, Operation, Route, Rule
from motif.agent.kernel.permission import isolates_tenants
from motif.agent.kernel.permission_value import Permission
from motif.agent.kernel.policy.layers import PolicyLayer
from motif.agent.kernel.policy.view import BundlePhase
from motif.agent.platform.authorization import ApprovalRule, approved
from motif.agent.ports.journal import EffectJournal, journal_traits
from motif.agent.ports.policy import PolicyVersionSink
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.security.config import (
    SecurityConfig,
    SecurityPosture,
    SigningPath,
    environment_capabilities,
    fail,
    granted_permissions,
    label_signing,
    receipt_signing,
)
from motif.agent.sdk.security.release_basis import (
    FailClosedRule,
    HolderRelease,
    ReleaseBasis,
    StaticRelease,
    release_source,
)
from motif.agent.sdk.security.validation import (
    DurableStateFacts,
    InformationFlowDeclaration,
    durable_state_facts,
    has_tool_routes,
    replay_guard_is_durable,
    validate_audit,
    validate_declarations,
    validate_information_flow,
    validate_signing,
    warn_of_development_risk,
)

MODULE = "sdk/security/assembly.py"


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
    release_enforced: bool
    directory_isolates_tenants: bool
    granted_permissions: frozenset[Permission] | None
    audit_principals_fingerprinted: bool
    released_returns_checked: bool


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
        validate_declarations(config, adapters, policy_layers, journal)
        warn_of_development_risk(config)
        self._release = release_source(config, registry, policy_layers)
        self._labels_in_use = bool(destinations or declassifiers or source_labels)
        self._receipts_in_use = has_verifiers or self.policy_requires_assurance()
        validate_signing(
            config, receipts_in_use=self._receipts_in_use, labels_in_use=self._labels_in_use
        )
        self._information_flow_declaration = validate_information_flow(
            config, adapters, destinations, source_labels
        )
        validate_audit(config, audit)
        self._audit = audit
        self._config = config
        self._holder = config.policy_holder
        self._ledger = config.approval_ledger
        self._environment = environment_capabilities(config)
        self._environment_rule = self._built_environment_rule() if self._environment else None
        self._permission_rule = None if self._holder is None else self._built_permission_rule()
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
        return self.journal_in_use and not journal_traits(self.journal).durable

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
        if self._permission_rule is None:
            permission = Permission(operation.resource, operation.action)
            if not isinstance(self._release, StaticRelease):
                fail(MODULE, "policy_holder", "a holder release needs the permission rule")
            return self._release.permission_denial(permission)
        return self._permission_rule(operation)

    def _built_permission_rule(self) -> Rule:
        config = self._config
        if config.policy_holder is None or config.principal_directory is None:
            fail(MODULE, "principal_directory", "is required with a policy bundle")
        permission = BundlePermissionRule(
            config.policy_holder,
            config.principal_directory,
            config.purposes,
            config.allowed_delegations,
            delegation_proofs=config.delegation_proofs,
        )
        return FailClosedRule("permission_rule", permission)

    def rules(self) -> tuple[Rule, ...]:
        rules: list[Rule] = []
        if self._holder is not None and self._permission_rule is not None:
            rules.append(FailClosedRule("bundle_rule", BundleRule(self._holder)))
            rules.append(self._permission_rule)
        if self._environment_rule is not None:
            rules.append(FailClosedRule("environment_rule", self._environment_rule))
        if self._ledger is not None:
            rules.append(FailClosedRule("approval_rule", ApprovalRule(self._ledger)))
        return tuple(rules)

    def guards(self) -> tuple[ExecutionGuard, ...]:
        return () if self._environment_rule is None else (self._environment_rule,)

    def protect(self, route: Route, adapter: Adapter) -> Adapter:
        ledger = self._ledger
        if ledger is not None and ledger.requirements.requires(route):
            hook = None if self._audit is None else self._audit.consumption_hook
            return approved(adapter, ledger, route, hook)
        return adapter

    def bind(self, kernel: Kernel, *policy_sinks: PolicyVersionSink) -> None:
        """Attach the kernel, ``policy_sinks``, the approval ledger and the audit to the holder."""
        if self._holder is not None:
            if isinstance(self._release, HolderRelease):
                self._holder.add_validator(self._release.problem)
            for sink in (*policy_sinks, kernel):
                self._holder.attach(sink)
            if self._ledger is not None:
                self._holder.attach(self._ledger)
        if self._audit is not None:
            if self._holder is not None:
                self._holder.attach(self._audit)
            kernel.add_execution_guard(self._audit.execution_guard)

    def protection_facts(self, *, released_returns_checked: bool) -> ProtectionFacts:
        view = None if self._holder is None else self._holder.view()
        audit = self._audit
        config = self._config
        return ProtectionFacts(
            posture=config.posture,
            policy_phase=None if view is None else view.phase,
            policy_label=None if view is None else view.label,
            pending_revocations=frozenset() if view is None else view.pending_revocations,
            bundle_attached=view is not None,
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
            replay_guard_durable=replay_guard_is_durable(config),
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
            released_returns_checked=released_returns_checked,
        )

    @property
    def release_enforced(self) -> bool:
        return not self._config.allow_unenforced_release

    def _built_environment_rule(self) -> EnvironmentRule:
        config = self._config
        if (
            config.environment_verifier is None
            or config.environment_evidence is None
            or config.environment_id is None
        ):
            fail(
                MODULE,
                "environment",
                "verifier, evidence and id are required for the environment rule",
            )
        return EnvironmentRule(
            config.environment_verifier,
            config.environment_evidence,
            config.environment_id,
            self._environment,
        )


__all__ = ["ClosedEffectJournal", "ProtectionFacts", "SecurityAssembly"]
