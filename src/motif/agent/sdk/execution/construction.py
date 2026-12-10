from collections.abc import (
    Callable,
    Iterable,
    Mapping,
    Sequence,
)
from dataclasses import replace
from datetime import timedelta
from types import MappingProxyType
from typing import Any, Self

from motif.agent.core.assurance.receipt import (
    DiagnosticRecords,
    ReceiptAuthority,
    Verifier,
)
from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.assurance.release import ReleaseGate
from motif.agent.core.audit import (
    AsyncAuditSink,
    AuditSink,
    EventObserver,
    TraceLink,
)
from motif.agent.core.checks import require_flag
from motif.agent.core.effects.journal import EffectJournal
from motif.agent.core.effects.managed import ManagedEffect
from motif.agent.core.effects.state import RecoveryMode
from motif.agent.core.mediation.kernel import Adapter, Kernel, Route, Rule
from motif.agent.core.mediation.labels import (
    Declassifier,
    Destination,
    DisclosureRule,
    LabelAuthority,
    LabelTracker,
    SecurityLabel,
)
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import Clock, wall_clock
from motif.agent.core.runs.run_identity import OpenRuns, RunSequence
from motif.agent.sdk.agents.policy_scope import (
    AgentPolicyScope,
    PolicyScopeMode,
    require_policy_scope_mode,
    warn_when_union_mixes_requirements,
)
from motif.agent.sdk.agents.tool_keys import require_tool_keys
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.audit.observation import ResultObserver
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.adapters import JsonFunction
from motif.agent.sdk.execution.development import (
    DEVELOPMENT_LAYER,
    FaultProfile,
    FaultyTransport,
    Fidelity,
    declared_registry,
    development_adapters,
)
from motif.agent.sdk.execution.limits import DEFAULT_LIMITS, RuntimeLimits
from motif.agent.sdk.execution.parallel import SharedSlots
from motif.agent.sdk.execution.policy import RuntimePolicy
from motif.agent.sdk.execution.runs import (
    RunAdmission,
)
from motif.agent.sdk.execution.wiring import (
    LOCAL_POLICY_VERSION,
    RuntimeComponents,
    assemble_adapters,
    disclosure_rule,
    group_by_dimension,
    http_providers,
    label_services,
    local_policy_version,
    receipt_services,
    resolve_agent_scope,
    resolve_clock,
    resolve_routes,
    warn_unrequired_verifiers,
    with_agent_layers,
)
from motif.agent.sdk.profile import Profile, _configured
from motif.agent.sdk.security.config import (
    SecurityAssembly,
    SecurityConfig,
    SecurityConfigurationError,
    SecurityPosture,
)
from motif.agent.sdk.security.signing import LabelIssuer, ReceiptIssuer

MODULE = "sdk/execution/construction.py"

PERMIT_TTL = timedelta(seconds=30)


def _require_profile(profile: object) -> None:
    if profile is not None and not isinstance(profile, Profile):
        raise SdkError(f"{MODULE}: profile: must be a Profile, such as one a pack provides")


class RuntimeConstruction(RuntimePolicy):
    """Builds a runtime from its parts; local and development assemble the parts."""

    _http_providers: Mapping[str, Any] = MappingProxyType({})

    def __init__(
        self,
        *,
        authority: ReceiptAuthority,
        issuer: ReceiptIssuer,
        gate: ReleaseGate,
        security: SecurityAssembly,
        verifiers: Mapping[str, Sequence[Verifier]],
        effects: ManagedEffect,
        kernel: Kernel,
        tracker: LabelTracker,
        labels: LabelAuthority,
        label_issuer: LabelIssuer,
        source_labels: Mapping[Route, SecurityLabel],
        clock: Clock,
        registry: AssuranceRegistry,
        components: RuntimeComponents | None = None,
        audit: AuditEmitter | None = None,
        result_observers: tuple[ResultObserver, ...] = (),
        disclosure: DisclosureRule | None = None,
        limits: RuntimeLimits = DEFAULT_LIMITS,
        run_sequence: RunSequence | None = None,
        open_runs: OpenRuns,
        agent_scope: AgentPolicyScope | None = None,
        policy_scope: PolicyScopeMode = "union",
        allow_agent_cycles: bool = False,
        require_released_returns: bool = False,
        profile: Profile | None = None,
    ) -> None:
        _require_profile(profile)
        self.profile = profile
        self.require_released_returns = require_flag(
            MODULE, "require_released_returns", require_released_returns
        )
        self.allow_agent_cycles = require_flag(MODULE, "allow_agent_cycles", allow_agent_cycles)
        self.max_agent_depth = limits.max_agent_depth
        self.max_parallel_verifications = limits.max_parallel_verifications
        self.verification_slots = SharedSlots(limits.max_verifications_in_flight)
        self.policy_scope = policy_scope
        self._runs = RunAdmission(open_runs, limits, sequence=run_sequence)
        if result_observers and security.posture is SecurityPosture.SECURE:
            raise SecurityConfigurationError(
                f"{MODULE}: result_observers: block results and release candidates "
                "leave the mediation boundary, so they are refused in the SECURE posture"
            )
        self.result_observers = result_observers
        super().__init__(
            security=security,
            audit=audit
            or AuditEmitter(
                sink=None, clock=clock, fail_closed=False, policy_version=LOCAL_POLICY_VERSION
            ),
            issuer=issuer,
            tracker=tracker,
            label_issuer=label_issuer,
            source_labels=source_labels,
            disclosure=disclosure,
            agent_scope=agent_scope,
        )
        self.authority = authority
        self._registry = registry
        self.components = components or RuntimeComponents({}, (), ())
        self.gate = gate
        self.verifiers: dict[str, tuple[Verifier, ...]] = {
            dimension_id: _configured(group, profile) for dimension_id, group in verifiers.items()
        }
        self.effects = effects
        self.kernel = kernel
        self.labels = labels
        self.clock = clock

    @classmethod
    def local(
        cls,
        *,
        registry: AssuranceRegistry,
        verifiers: Sequence[Verifier],
        policy_layers: Sequence[PolicyLayer] | None = None,
        security: SecurityConfig | None = None,
        adapters: Mapping[Route, Adapter] | None = None,
        recovery: Mapping[Route, RecoveryMode] | None = None,
        rules: Sequence[Rule] = (),
        fidelity: Fidelity = "fast",
        faults: FaultProfile | None = None,
        clock: Clock | None = None,
        audit_clock: Clock | None = None,
        journal: EffectJournal | None = None,
        destinations: Mapping[str, Destination] | None = None,
        declassifiers: Mapping[str, Declassifier] | None = None,
        source_labels: Mapping[Route, SecurityLabel] | None = None,
        audit: AuditSink | AsyncAuditSink | None = None,
        observers: Sequence[EventObserver] = (),
        result_observers: Sequence[ResultObserver] = (),
        trace_link: TraceLink | None = None,
        agents: Sequence[Callable[..., Any]] = (),
        registered: Sequence[Any] = (),
        diagnostic_records: DiagnosticRecords | None = None,
        limits: RuntimeLimits = DEFAULT_LIMITS,
        run_sequence: RunSequence | None = None,
        policy_scope: PolicyScopeMode | None = None,
        allow_agent_cycles: bool = False,
        require_released_returns: bool = False,
        profile: Profile | None = None,
    ) -> Self:
        _require_profile(profile)
        verifiers = _configured(verifiers, profile)
        config = security if security is not None else SecurityConfig()
        if policy_scope is None:
            policy_scope = "union" if config.policy_holder is not None else "agent"
        require_policy_scope_mode(policy_scope)
        clock = resolve_clock(clock, config)
        grouped = group_by_dimension(verifiers)
        adapters, recovery = resolve_routes(adapters, recovery, registered)
        layers = with_agent_layers(config, policy_layers, agents)
        agent_scope = resolve_agent_scope(
            policy_scope, config, registry, policy_layers=policy_layers, agents=agents
        )
        if policy_scope == "union" and config.policy_holder is None:
            warn_when_union_mixes_requirements(agents)
        open_runs = OpenRuns()
        policy_version = local_policy_version(layers)
        emitter = AuditEmitter(
            sink=audit,
            clock=audit_clock or wall_clock,
            fail_closed=config.posture is SecurityPosture.SECURE,
            policy_version=policy_version,
            observers=observers,
            trace_link=trace_link,
        )
        assembly = SecurityAssembly(
            config,
            registry=registry,
            policy_layers=layers,
            journal=journal,
            adapters=adapters,
            has_verifiers=bool(verifiers),
            destinations=destinations,
            declassifiers=declassifiers,
            source_labels=source_labels,
            audit=emitter,
        )
        authority, issuer = receipt_services(
            assembly,
            verifiers,
            clock=clock,
            policy_version=policy_version,
            diagnostic_records=diagnostic_records,
            open_runs=open_runs,
            max_evidence_records=limits.max_evidence_records,
        )
        if config.policy_holder is not None:
            config.policy_holder.attach(authority)
            config.policy_holder.attach(issuer)
        labels, label_issuer = label_services(assembly, declassifiers or {}, open_runs)
        tracker = LabelTracker(open_runs=open_runs)
        disclosure = disclosure_rule(destinations, tracker, labels)
        transport = FaultyTransport(fidelity, faults or FaultProfile(), clock)
        kernel = Kernel(
            adapters=assemble_adapters(
                adapters,
                assembly,
                transport=transport,
                emitter=emitter,
                tracker=tracker,
                source_labels=source_labels or {},
            ),
            rules=(*assembly.rules(), *(() if disclosure is None else (disclosure,)), *rules),
            clock=clock,
            permit_ttl=PERMIT_TTL,
            execution_guards=assembly.guards(),
            open_runs=open_runs,
            max_outstanding_permits=limits.max_outstanding_permits,
        )
        assembly.bind(kernel)
        if assembly.journal_in_use and not assembly.volatile_journal:
            require_tool_keys(MODULE, registered)
        return cls(
            authority=authority,
            issuer=issuer,
            gate=ReleaseGate(
                authority,
                require_sealed=assembly.require_sealed,
                diagnostics=issuer.diagnostics,
            ),
            security=assembly,
            verifiers=grouped,
            effects=ManagedEffect(
                kernel, assembly.journal, recovery, on_transition=emitter.transition_hook
            ),
            kernel=kernel,
            tracker=tracker,
            labels=labels,
            label_issuer=label_issuer,
            source_labels=source_labels or {},
            disclosure=disclosure,
            limits=limits,
            run_sequence=run_sequence,
            open_runs=open_runs,
            agent_scope=agent_scope,
            policy_scope=policy_scope,
            allow_agent_cycles=allow_agent_cycles,
            require_released_returns=require_released_returns,
            profile=profile,
            clock=clock,
            registry=registry,
            components=RuntimeComponents(
                dict(adapters),
                tuple(verifiers),
                tuple(layers or ()),
                tuple(agents),
                tuple(registered),
            ),
            audit=emitter,
            result_observers=tuple(result_observers),
        )

    @classmethod
    def development(
        cls,
        *,
        models: Mapping[str, JsonFunction] | None = None,
        providers: Sequence[Any] = (),
        agents: Sequence[Callable[..., Any]] = (),
        registered: Sequence[Any] = (),
        verifiers: Sequence[Verifier] = (),
        registry: AssuranceRegistry | None = None,
        observers: Sequence[EventObserver] = (),
        result_observers: Sequence[ResultObserver] = (),
        adapters: Mapping[Route, Adapter] | None = None,
        audit: AuditSink | AsyncAuditSink | None = None,
        require: Iterable[str] = (),
        revisable: Iterable[str] = (),
        enforce: bool = True,
        policy_scope: PolicyScopeMode | None = None,
        allow_agent_cycles: bool = False,
        require_released_returns: bool = False,
        profile: Profile | None = None,
    ) -> Self:
        required = frozenset(require)
        revisable_dimensions = frozenset(revisable)
        warn_unrequired_verifiers(verifiers, agents, required)
        security = SecurityConfig.development()
        if not enforce:
            security = replace(security, allow_unenforced_release=True)
        layer = PolicyLayer(
            DEVELOPMENT_LAYER,
            required_dimensions=required,
            revisable_dimensions=revisable_dimensions or None,
        )
        runtime = cls.local(
            registry=registry
            or declared_registry(agents, verifiers, required | revisable_dimensions),
            verifiers=verifiers,
            policy_layers=[layer],
            security=security,
            adapters=development_adapters(models or {}, providers, adapters or {}),
            audit=audit,
            observers=observers,
            result_observers=result_observers,
            agents=agents,
            registered=registered,
            policy_scope=policy_scope,
            allow_agent_cycles=allow_agent_cycles,
            require_released_returns=require_released_returns,
            profile=profile,
        )
        runtime._http_providers = http_providers(providers)
        return runtime


__all__ = ["RuntimeConstruction"]
