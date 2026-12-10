import asyncio
import logging
import math
import os
import threading
import warnings
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Iterable,
    Mapping,
    Sequence,
)
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    DiagnosticRecords,
    Receipt,
    ReceiptAuthority,
    SealedReceiptSet,
    VerificationCalls,
    Verifier,
    declared_evidence_use,
)
from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.assurance.release import (
    ReleaseGate,
    ReleasePolicy,
)
from motif.agent.core.audit import (
    AsyncAuditSink,
    AuditEventType,
    AuditSink,
    EventObserver,
    TraceLink,
)
from motif.agent.core.digest import Snapshot, canonical_json, snapshot_of
from motif.agent.core.effects import (
    EffectCertainty,
    EffectJournal,
    EffectState,
    IllegalTransition,
    InMemoryJournal,
    JournalUnavailable,
    ManagedEffect,
    RecoveryMode,
    RetryNotSafe,
)
from motif.agent.core.mediation.kernel import (
    Adapter,
    Kernel,
    Operation,
    OperationKind,
    Route,
    Rule,
)
from motif.agent.core.mediation.labels import (
    DeclassificationGrant,
    Declassifier,
    Destination,
    DisclosureRule,
    LabelAuthority,
    LabelError,
    LabelTracker,
    SecurityLabel,
    SignedLabel,
)
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.core.policy.bundle import layer_to_json
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import Clock, wall_clock
from motif.agent.core.runs.ids import new_id
from motif.agent.core.runs.run_identity import (
    RUN_CAPACITY_EXCEEDED,
    RUN_ID_ACTIVE,
    RUN_ID_SUSPENDED,
    SUSPENDED_CAPACITY_EXCEEDED,
    ExternalRunId,
    OpenRuns,
    RunAdmissionRefused,
    RunIdentity,
    RunSequence,
)
from motif.agent.core.signing import HmacVerifier, SignatureVerifier, Signer
from motif.agent.sdk.agents.delegation import DELEGATED_RUN_SEPARATOR
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of, route_text
from motif.agent.sdk.agents.policy_scope import (
    AgentPolicyScope,
    PolicyScopeMode,
    agent_layers_of,
    build_agent_scope,
    require_policy_scope_mode,
    warn_when_union_mixes_requirements,
)
from motif.agent.sdk.agents.tool_keys import require_tool_keys
from motif.agent.sdk.audit.emitter import (
    RUNTIME_RUN_ID,
    AuditEmitter,
    OperationAudit,
)
from motif.agent.sdk.audit.observation import ResultObserver
from motif.agent.sdk.errors import (
    EffectIdConflict,
    RunCapacityExceeded,
    RunIdActive,
    RuntimeClosed,
    SdkError,
    SdkWarning,
)
from motif.agent.sdk.execution.adapters import JsonFunction
from motif.agent.sdk.execution.analysis import AnalysisSnapshot, KnownDimensions
from motif.agent.sdk.execution.context import (
    ENTRY_ATTRIBUTE,
    Context,
    EffectAuditWriteFailed,
    failure_reason,
)
from motif.agent.sdk.execution.development import (
    DEVELOPMENT_LAYER,
    FaultProfile,
    FaultyTransport,
    Fidelity,
    VirtualClock,
    declared_registry,
    development_adapters,
)
from motif.agent.sdk.execution.lifecycle import RunNotActive as RunNotActive
from motif.agent.sdk.execution.lifecycle import enter_run, leave_run
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS as DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.execution.limits import DEFAULT_LIMITS, RuntimeLimits
from motif.agent.sdk.execution.limits import DEFAULT_MAX_OPEN_RUNS as DEFAULT_MAX_OPEN_RUNS
from motif.agent.sdk.execution.limits import (
    DEFAULT_MAX_SUSPENDED_RUNS as DEFAULT_MAX_SUSPENDED_RUNS,
)
from motif.agent.sdk.execution.parallel import SharedSlots
from motif.agent.sdk.profile import Profile, _configured
from motif.agent.sdk.release.verification import RELEASE_TARGET
from motif.agent.sdk.release.verification import combine_verdicts as combine_verdicts
from motif.agent.sdk.release.verification import identity_of as _identity_of
from motif.agent.sdk.security.config import (
    DISCLOSURE_KINDS,
    OUTBOUND_SOURCE_KINDS,
    ReleaseBasis,
    SecurityAssembly,
    SecurityConfig,
    SecurityConfigurationError,
    SecurityPosture,
    SecurityReport,
    SigningPath,
    unavailable_release_policy,
)
from motif.agent.sdk.security.report import build_security_report
from motif.agent.sdk.security.signing import HmacSigner, LabelIssuer, ReceiptIssuer

MODULE = "sdk/execution/runtime.py"

LOCAL_ISSUER = "local-authority"
LOCAL_POLICY_VERSION = "local-policy"
LOCAL_LABEL_ISSUER = "local-label-authority"
PERMIT_TTL = timedelta(seconds=30)
CANCELLED_RUN_GRACE_SECONDS = 5.0
OPERATOR_RESOLUTION = "operator_resolution"
RESOLVE_TARGET = "effect:resolve"
EffectResolution = Literal["confirmed", "failed", "human_review"]
RESOLUTIONS: Mapping[str, EffectState] = MappingProxyType(
    {
        "confirmed": EffectState.CONFIRMED,
        "failed": EffectState.FAILED,
        "human_review": EffectState.HUMAN_REVIEW,
    }
)


PROFILE_ATTRIBUTE = "profile"


@dataclass(frozen=True)
class RuntimeHealth:
    closed: bool
    open_runs: int
    journal_ok: bool
    audit_ok: bool
    audit_pending: int | None = None
    detail: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        return not self.closed and self.journal_ok and self.audit_ok


RECEIPT_TTL = timedelta(minutes=5)


@dataclass(frozen=True)
class RuntimeComponents:
    adapters: Mapping[Route, object]
    verifiers: tuple[Verifier, ...]
    policy_layers: tuple[PolicyLayer, ...]
    agents: tuple[Callable[..., Any], ...] = ()
    registered: tuple[Any, ...] = ()


class _ClosedSigningPath:
    symmetric = False

    def __init__(self, feature: str) -> None:
        self._feature = feature

    def sign(self, payload: bytes) -> str:
        raise SdkError(f"{MODULE}: {self._feature}: not in use; no signing key is configured")

    def verify(self, payload: bytes, tag: str) -> bool:
        return False


def _signing_pair(path: SigningPath, *, in_use: bool) -> tuple[Signer, SignatureVerifier]:
    if not in_use:
        closed = _ClosedSigningPath(path.plural)
        return closed, closed
    if path.signer is not None and path.verifier is not None:
        return path.signer, path.verifier
    return HmacSigner(path.symmetric_key), HmacVerifier(path.symmetric_key)


class SourceLabeledAdapter:
    def __init__(self, inner: Adapter, tracker: LabelTracker, label: SecurityLabel) -> None:
        self._inner = inner
        self._tracker = tracker
        self._label = label

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        try:
            return await self._inner(content, operation)
        finally:
            self._tracker.observe(operation.run_id, self._label)


def _label_source(adapter: Adapter, tracker: LabelTracker, label: SecurityLabel | None) -> Adapter:
    if label is None:
        return adapter
    return SourceLabeledAdapter(adapter, tracker, label)


def _assemble_adapters(
    adapters: Mapping[Route, Adapter],
    assembly: SecurityAssembly,
    transport: FaultyTransport,
    emitter: AuditEmitter,
    tracker: LabelTracker,
    source_labels: Mapping[Route, SecurityLabel],
) -> dict[Route, Adapter]:
    return {
        route: _label_source(
            assembly.protect(route, transport.wrap(emitter.traced(adapter))),
            tracker,
            source_labels.get(route),
        )
        for route, adapter in adapters.items()
    }


def _merge_routes(
    name: str, declared: Mapping[Route, Any], decorated: Mapping[Route, Any]
) -> dict[Route, Any]:
    clashing = sorted(route_text(route) for route in set(declared) & set(decorated))
    if clashing:
        raise SdkError(f"{MODULE}: {name}: {clashing} are also declared by a @register")
    return {**declared, **decorated}


_RUN_REFUSALS: dict[str, type[SdkError]] = {
    RUN_ID_ACTIVE: RunIdActive,
    RUN_ID_SUSPENDED: RunIdActive,
    RUN_CAPACITY_EXCEEDED: RunCapacityExceeded,
    SUSPENDED_CAPACITY_EXCEEDED: RunCapacityExceeded,
}


def _registered_routes(
    registered: Sequence[Any],
) -> tuple[dict[Route, Adapter], dict[Route, RecoveryMode]]:
    adapters: dict[Route, Adapter] = {}
    recovery: dict[Route, RecoveryMode] = {}
    for function in registered:
        spec = node_spec_of(function)
        if spec is None or spec.kind is not NodeKind.REGISTERED or spec.route is None:
            raise SdkError(f"{MODULE}: registered: {function!r} is not decorated with @register")
        if spec.route in adapters:
            raise SdkError(f"{MODULE}: registered: {route_text(spec.route)} is registered twice")
        adapters[spec.route] = function.adapter
        if function.recovery is not None:
            recovery[spec.route] = function.recovery
    return adapters, recovery


def _with_agent_layers(
    config: SecurityConfig,
    policy_layers: Sequence[PolicyLayer] | None,
    agents: Sequence[Callable[..., Any]],
) -> list[PolicyLayer] | None:
    layers = agent_layers_of(agents)
    if config.policy_holder is not None or (policy_layers is None and not layers):
        return None if policy_layers is None else list(policy_layers)
    return [*(policy_layers or ()), *layers.values()]


def _resolve_agent_scope(
    mode: PolicyScopeMode,
    config: SecurityConfig,
    registry: AssuranceRegistry,
    policy_layers: Sequence[PolicyLayer] | None,
    agents: Sequence[Callable[..., Any]],
) -> AgentPolicyScope | None:
    if mode != "agent":
        return None
    if config.policy_holder is not None:
        raise SecurityConfigurationError(
            f"{MODULE}: policy_scope: 'agent' needs static policy layers; the "
            "signed "
            "bundle of a policy_holder defines the release policy of every agent"
        )
    layers = agent_layers_of(agents)
    if not layers:
        return None
    return build_agent_scope(registry, list(policy_layers or ()), layers)


def local_policy_version(layers: Sequence[PolicyLayer] | None) -> str:
    if not layers:
        return LOCAL_POLICY_VERSION
    composition = sorted((layer_to_json(layer) for layer in layers), key=canonical_json)
    return f"{LOCAL_POLICY_VERSION}:{snapshot_of(composition).digest[:16]}"


def _group_by_dimension(verifiers: Sequence[Verifier]) -> dict[str, tuple[Verifier, ...]]:
    seen: set[tuple[str, str, str]] = set()
    grouped: dict[str, list[Verifier]] = {}
    for verifier in verifiers:
        identity = _identity_of(verifier)
        if identity in seen:
            raise SdkError(f"{MODULE}: verifiers: duplicate registration of {identity}")
        seen.add(identity)
        grouped.setdefault(verifier.dimension_id, []).append(verifier)
    return {dimension_id: tuple(group) for dimension_id, group in grouped.items()}


DEFAULT_PRINCIPAL = PrincipalContext(
    requester=PrincipalRef("user", "local-user"),
    actor=PrincipalRef("agent", "local-agent"),
    service=PrincipalRef("service", "local-service"),
    tenant_id="local-tenant",
)


def _receipt_services(
    assembly: SecurityAssembly,
    verifiers: Sequence[Verifier],
    *,
    clock: Clock,
    policy_version: str,
    diagnostic_records: DiagnosticRecords | None,
    open_runs: OpenRuns,
    max_evidence_records: int,
) -> tuple[ReceiptAuthority, ReceiptIssuer]:
    qualified = frozenset(_identity_of(v) for v in verifiers)
    evidence_blind = frozenset(_identity_of(v) for v in verifiers if not declared_evidence_use(v))
    signer, receipt_verifier = _signing_pair(
        assembly.receipt_signing, in_use=assembly.receipts_in_use
    )
    authority = ReceiptAuthority(
        issuer_id=LOCAL_ISSUER,
        verifier=receipt_verifier,
        clock=clock,
        qualified=qualified,
        policy_version=policy_version,
        open_runs=open_runs,
        max_evidence_records=max_evidence_records,
        evidence_blind=evidence_blind,
    )
    issuer = ReceiptIssuer(
        LOCAL_ISSUER,
        signer,
        authority,
        clock,
        RECEIPT_TTL,
        policy_version,
        qualified,
        diagnostic_records=diagnostic_records,
        evidence_blind=evidence_blind,
    )
    return authority, issuer


def _label_services(
    assembly: SecurityAssembly, declassifiers: Mapping[str, Declassifier], open_runs: OpenRuns
) -> tuple[LabelAuthority, LabelIssuer]:
    label_signer, label_verifier = _signing_pair(
        assembly.label_signing, in_use=assembly.labels_in_use
    )
    labels = LabelAuthority(LOCAL_LABEL_ISSUER, label_verifier, declassifiers, open_runs)
    return labels, LabelIssuer(LOCAL_LABEL_ISSUER, label_signer, labels)


def _resolve_clock(clock: Clock | None, config: SecurityConfig) -> Clock:
    if clock is None:
        clock = wall_clock if config.posture is SecurityPosture.SECURE else VirtualClock()
    if clock().tzinfo is None:
        raise SdkError(f"{MODULE}: clock: must return a time-zone-aware datetime")
    return clock


def _resolve_routes(
    adapters: Mapping[Route, Adapter] | None,
    recovery: Mapping[Route, RecoveryMode] | None,
    registered: Sequence[Any],
) -> tuple[dict[Route, Adapter], dict[Route, RecoveryMode]]:
    tool_adapters, tool_recovery = _registered_routes(registered)
    merged_adapters = _merge_routes("adapters", adapters or {}, tool_adapters)
    merged_recovery = _merge_routes("recovery", recovery or {}, tool_recovery)
    for route in merged_recovery:
        if route[0] is not OperationKind.TOOL_CALL:
            raise SdkError(
                f"{MODULE}: recovery: {route_text(route)} is not a tool call; "
                "ctx.invoke would run it without the effect journal"
            )
    return merged_adapters, merged_recovery


def _disclosure_rule(
    destinations: Mapping[str, Destination] | None,
    tracker: LabelTracker,
    labels: LabelAuthority,
) -> DisclosureRule | None:
    if destinations is None:
        return None
    return DisclosureRule(
        tracker,
        labels,
        destinations,
        DISCLOSURE_KINDS,
        public_when_undeclared=OUTBOUND_SOURCE_KINDS,
    )


def _http_providers(providers: Sequence[Any]) -> Mapping[str, Any]:
    return MappingProxyType(
        {
            provider.resource: provider
            for provider in providers
            if isinstance(getattr(provider, "resource", None), str)
            and callable(getattr(provider, "client", None))
        }
    )


def _require_profile(profile: object) -> None:
    if profile is not None and not isinstance(profile, Profile):
        raise SdkError(f"{MODULE}: profile: must be a Profile, such as one a pack provides")


def _flag(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise SdkError(f"{MODULE}: {name}: must be True or False")
    return value


class Runtime:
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
        self.require_released_returns = _flag("require_released_returns", require_released_returns)
        self._agent_scope = agent_scope
        self.allow_agent_cycles = allow_agent_cycles
        self.max_agent_depth = limits.max_agent_depth
        self.max_parallel_verifications = limits.max_parallel_verifications
        self.verification_slots = SharedSlots(limits.max_verifications_in_flight)
        self.policy_scope = policy_scope
        self._max_open_runs = limits.max_open_runs
        self._max_suspended_runs = limits.max_suspended_runs
        self._run_sequence = run_sequence or RunSequence()
        self._open_runs = open_runs
        self._run_tasks = {}
        self._run_tasks_lock = threading.RLock()
        if result_observers and security.posture is SecurityPosture.SECURE:
            raise SecurityConfigurationError(
                f"{MODULE}: result_observers: block results and release candidates "
                "leave the mediation boundary, so they are refused in the SECURE posture"
            )
        self.result_observers = result_observers
        self.audit = audit or AuditEmitter(
            sink=None, clock=clock, fail_closed=False, policy_version=LOCAL_POLICY_VERSION
        )
        self.authority = authority
        self._registry = registry
        self.components = components or RuntimeComponents({}, (), ())
        self._source_labels = dict(source_labels)
        self._receipt_issuer = issuer
        self.gate = gate
        self._security = security
        self.verifiers: dict[str, tuple[Verifier, ...]] = {
            dimension_id: _configured(group, profile) for dimension_id, group in verifiers.items()
        }
        self.effects = effects
        self.kernel = kernel
        self.tracker = tracker
        self.labels = labels
        self._label_issuer = label_issuer
        self._disclosure = disclosure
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
    ) -> "Runtime":
        _require_profile(profile)
        verifiers = _configured(verifiers, profile)
        config = security if security is not None else SecurityConfig()
        if policy_scope is None:
            policy_scope = "union" if config.policy_holder is not None else "agent"
        require_policy_scope_mode(policy_scope)
        clock = _resolve_clock(clock, config)
        grouped = _group_by_dimension(verifiers)
        adapters, recovery = _resolve_routes(adapters, recovery, registered)
        layers = _with_agent_layers(config, policy_layers, agents)
        agent_scope = _resolve_agent_scope(policy_scope, config, registry, policy_layers, agents)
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
        authority, issuer = _receipt_services(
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
        labels, label_issuer = _label_services(assembly, declassifiers or {}, open_runs)
        tracker = LabelTracker(open_runs)
        disclosure = _disclosure_rule(destinations, tracker, labels)
        transport = FaultyTransport(fidelity, faults or FaultProfile(), clock)
        kernel = Kernel(
            adapters=_assemble_adapters(
                adapters, assembly, transport, emitter, tracker, source_labels or {}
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
            require_tool_keys(registered)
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
    ) -> "Runtime":
        required = frozenset(require)
        revisable_dimensions = frozenset(revisable)
        _warn_unrequired_verifiers(verifiers, agents, required)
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
        runtime._http_providers = _http_providers(providers)
        return runtime

    @property
    def posture(self) -> SecurityPosture:
        return self._security.posture

    @property
    def policy_version(self) -> str:
        return self.audit.policy_version

    def diagnostics_of(self, receipt: Receipt) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.diagnostics.get(receipt, ())

    def recall_diagnostics(self, receipt_id: str) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.recall_diagnostics(receipt_id)

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._security.release_basis().policy or unavailable_release_policy()

    def release_basis(self) -> ReleaseBasis:
        return self._security.release_basis()

    def release_state(self, agent_node_id: str | None = None) -> tuple[str, ReleaseBasis]:
        basis = self._security.release_basis()
        if self._agent_scope is not None and agent_node_id is not None:
            basis = self._agent_scope.basis_for(agent_node_id)
        return self.policy_version, basis

    def permission_denial(self, operation: Operation) -> str | None:
        return self._security.permission_denial(operation)

    def security_report(self) -> SecurityReport:
        return build_security_report(self._security.protection_facts())

    async def issue_receipt(
        self,
        verifier: Verifier,
        calls: VerificationCalls,
        subject: Snapshot,
        evidence: Sequence[Snapshot] = (),
        run_id: str | None = None,
    ) -> Receipt:
        self.require_receipts()
        return await self._receipt_issuer.issue(verifier, calls, subject, evidence, run_id)

    def seal_receipts(
        self, run_id: str, subject_digest: str, receipts: Sequence[Receipt]
    ) -> SealedReceiptSet:
        self.require_receipts()
        return self._receipt_issuer.seal(run_id, subject_digest, receipts)

    def supersede_receipt(self, run_id: str, held: Receipt, newer: Receipt) -> None:
        self.require_receipts()
        self._receipt_issuer.supersede(run_id, held, newer)

    @property
    def receipts_in_use(self) -> bool:
        return self._security.receipts_in_use

    @property
    def release_enforced(self) -> bool:
        return self._security.release_enforced

    def require_receipts(self) -> None:
        if not self.receipts_in_use:
            raise SdkError(
                f"{MODULE}: receipts: not in use; register a verifier and configure "
                "receipt "
                "keys to issue receipts"
            )

    def observe_replayed_source(self, route: Route, run_id: str) -> None:
        label = self._source_labels.get(route)
        if label is not None:
            self.tracker.observe(run_id, label)

    def release_disclosure_denial(self, run_id: str, payload_digest: str) -> str | None:
        if self._disclosure is None:
            return None
        return self._disclosure.release_denial(run_id, payload_digest, RELEASE_TARGET)

    @property
    def labels_in_use(self) -> bool:
        return self._security.labels_in_use

    def require_labels(self) -> None:
        if not self.labels_in_use:
            raise LabelError(
                f"{MODULE}: labels: not in use; declare destinations, declassifiers "
                "or "
                "source_labels to enable labels"
            )

    def issue_label(self, run_id: str, value: Snapshot, label: SecurityLabel) -> SignedLabel:
        self.require_labels()
        return self._label_issuer.label(run_id, value, label)

    def issue_declassification(
        self, run_id: str, declassifier_id: str, input_label: SecurityLabel, output: Snapshot
    ) -> DeclassificationGrant:
        self.require_labels()
        return self._label_issuer.declassify(run_id, declassifier_id, input_label, output)

    def verifiers_for(self, dimension_id: str) -> tuple[Verifier, ...]:
        return self.verifiers.get(dimension_id, ())

    def _issue_identity(self, external_id: str) -> RunIdentity:
        return self._run_sequence.allocate(ExternalRunId(self.clock(), external_id))

    def _context(
        self,
        external_id: str,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        identity: RunIdentity | None = None,
    ) -> "Context":
        return Context(self, identity or self._issue_identity(external_id), principal)

    def _require_principal(self, principal: PrincipalContext) -> None:
        if self.posture is SecurityPosture.SECURE and principal == DEFAULT_PRINCIPAL:
            raise SecurityConfigurationError(
                f"{MODULE}: run: the SECURE posture needs the principal of the "
                "caller; "
                "the default principal would run every caller as one user and tenant. Pass "
                "principal=PrincipalContext(...) to app.arun, runtime.run, ExecutionRequest or "
                "OutputGate.check, or principal= to motif.agent.ext.integrations.fastapi.install"
            )

    _closed = False
    _released = False
    _draining: "asyncio.Future[None] | None" = None
    _releasing: "asyncio.Future[None] | None" = None
    _journal_closed = False
    _run_tasks: dict[str, "asyncio.Task[Any] | None"]
    _idle_waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def released(self) -> bool:
        return self._released

    async def aclose(self, *, drain_seconds: float | None = None) -> None:
        if drain_seconds is not None:
            _require_drain_seconds(drain_seconds)
        self._closed = True
        if drain_seconds is not None and self._draining is None:
            self._draining = asyncio.ensure_future(self._drain(drain_seconds, _current_task()))
            self._draining.add_done_callback(self._drain_ended)
        if self._draining is not None:
            await asyncio.shield(self._draining)
        if self._released:
            return
        if self._releasing is None:
            self._releasing = asyncio.ensure_future(self._release())
            self._releasing.add_done_callback(self._release_ended)
        await asyncio.shield(self._releasing)

    async def _release(self) -> None:
        try:
            await self.audit.aclose()
        finally:
            await self._close_journal()
        self._released = True

    async def _close_journal(self) -> None:
        closing = getattr(self._security.journal, "close", None)
        if self._journal_closed or not callable(closing):
            return
        await self.effects.read_journal(lambda journal: closing())
        self._journal_closed = True

    def _release_ended(self, releasing: "asyncio.Future[None]") -> None:
        if releasing.cancelled() or releasing.exception() is not None:
            self._releasing = None

    def _drain_ended(self, draining: "asyncio.Future[None]") -> None:
        if draining.cancelled() or draining.exception() is not None:
            self._draining = None

    async def _drain(self, seconds: float, caller: "asyncio.Task[Any] | None") -> None:
        self._closed = True
        if await self._runs_finished(seconds, caller):
            return
        for task in set(self._other_run_tasks(caller)):
            loop = task.get_loop()
            if loop is asyncio.get_running_loop():
                task.cancel()
            else:
                loop.call_soon_threadsafe(task.cancel)
        if not await self._runs_finished(CANCELLED_RUN_GRACE_SECONDS, caller):
            logging.getLogger(__name__).warning(
                f"{MODULE}: aclose: %d runs did not end after they were cancelled; closing anyway",
                len(self._other_run_tasks(caller)),
            )

    def _other_run_tasks(self, caller: "asyncio.Task[Any] | None") -> list["asyncio.Task[Any]"]:
        with self._run_tasks_lock:
            tasks = tuple(self._run_tasks.values())
        return [
            task for task in tasks if task is not None and task is not caller and not task.done()
        ]

    async def _runs_finished(self, seconds: float, caller: "asyncio.Task[Any] | None") -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        while True:
            event = asyncio.Event()
            with self._run_tasks_lock:
                if not self._other_run_tasks(caller):
                    return True
                self._idle_waiter = (loop, event)
            try:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return False
                try:
                    await asyncio.wait_for(event.wait(), remaining)
                except TimeoutError:
                    return not self._other_run_tasks(caller)
            finally:
                with self._run_tasks_lock:
                    self._idle_waiter = None

    def _run_ended(self) -> None:
        with self._run_tasks_lock:
            waiter = self._idle_waiter
        if waiter is None:
            return
        loop, event = waiter
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            event.set()
        else:
            loop.call_soon_threadsafe(event.set)

    async def health(self) -> "RuntimeHealth":
        detail: list[str] = []
        journal_ok = True
        try:
            await self.effects.read_journal(lambda journal: journal.unfinished())
        except Exception as error:  # noqa: BLE001 -- health reports a failing journal instead of raising
            journal_ok = False
            detail.append(f"journal_unavailable:{type(error).__name__}")
        sink = getattr(self.audit, "_sink", None)
        audit_ok = True
        pending: int | None = None
        if sink is not None:
            if _flag_of(sink, "failed"):
                audit_ok = False
                detail.append("audit_failed")
            if _flag_of(sink, "closed"):
                audit_ok = False
                detail.append("audit_closed")
            if not _audit_path_writable(sink):
                audit_ok = False
                detail.append("audit_path_unwritable")
            queued = _attribute_of(sink, "pending")
            if isinstance(queued, int) and not isinstance(queued, bool):
                pending = queued
        if self._closed:
            detail.append("runtime_closed")
        return RuntimeHealth(
            closed=self._closed,
            open_runs=len(self._run_tasks),
            journal_ok=journal_ok,
            audit_ok=audit_ok,
            audit_pending=pending,
            detail=tuple(detail),
        )

    async def resolve_effect(
        self, effect_id: str, outcome: EffectResolution, *, operator: str
    ) -> EffectState:
        target = RESOLUTIONS.get(outcome) if isinstance(outcome, str) else None
        if target is None:
            raise SdkError(
                f"{MODULE}: resolve_effect: outcome must be one of {sorted(RESOLUTIONS)}"
            )
        if not isinstance(operator, str) or not operator:
            raise SdkError(f"{MODULE}: resolve_effect: operator must be named")
        if self._released:
            raise RuntimeClosed(
                f"{MODULE}: resolve_effect: the runtime is closed; resolve it from a running one"
            )
        effects = self.effects
        slot = await effects.latest_slot(effect_id)
        if slot.state is None:
            raise SdkError(f"{MODULE}: resolve_effect: effect '{effect_id}' has no record")
        if slot.state is not EffectState.UNKNOWN:
            raise _unresolvable(
                effect_id, slot.state, "only an unknown effect can be resolved", slot.certainty
            )
        meta = await effects.read_journal(lambda journal: journal.meta_of(slot.journal_id))
        operation_id = new_id()
        await self.audit.aemit(
            AuditEventType.OPERATION_AUTHORIZED,
            RUNTIME_RUN_ID,
            operation_id=operation_id,
            principal_id=operator,
            target=RESOLVE_TARGET,
            decision=target,
            reason_code=OPERATOR_RESOLUTION,
            attributes={"effect_id": slot.journal_id, "effect_route": route_text(meta.route)},
        )
        unit = OperationAudit(
            run_id=RUNTIME_RUN_ID,
            operation_id=operation_id,
            parent_operation_id=None,
            agent_id=None,
            node_id=None,
            principal_id=operator,
        )
        with self.audit.operation(unit):
            try:
                await effects.resolve(effect_id, target)
            except (RetryNotSafe, IllegalTransition) as refused:
                now = await effects.latest_slot(effect_id)
                raise _unresolvable(effect_id, now.state, str(refused), now.certainty) from refused
        if unit.unrecorded:
            raise EffectAuditWriteFailed(effect_id, target)
        return target

    def _require_journal_in_this_process(self) -> None:
        if not self._security.journal_in_use:
            return
        journal = self._security.journal
        owner = getattr(journal, "owner_pid", None)
        if isinstance(owner, int) and owner != os.getpid():
            raise JournalUnavailable(
                f"{MODULE}: run: the effect journal {type(journal).__name__} was "
                "opened "
                f"in process {owner} and this run is in forked process {os.getpid()}; it "
                "cannot see effects recorded by other processes. Build the runtime in each "
                "worker (for example in the FastAPI lifespan) or use PostgresEffectJournal"
            )

    def _claim_run(
        self,
        external_id: str,
        *,
        principal: PrincipalContext,
        resumes_suspended: bool = False,
        started_at: datetime | None = None,
        delegated: bool = False,
    ) -> RunIdentity:
        if self._closed:
            raise RuntimeClosed(
                f"{MODULE}: run: the runtime is closed; build a new one to start runs"
            )
        self._require_principal(principal)
        self._require_journal_in_this_process()
        if (
            not delegated
            and isinstance(external_id, str)
            and DELEGATED_RUN_SEPARATOR in external_id
        ):
            raise SdkError(
                f"{MODULE}: run: run id {external_id!r} contains "
                f"'{DELEGATED_RUN_SEPARATOR}', which is reserved for delegated runs"
            )
        identity = self._run_sequence.allocate(
            ExternalRunId(started_at or self.clock(), external_id)
        )
        try:
            self._open_runs.admit(
                identity,
                max_open=self._max_open_runs,
                max_suspended=self._max_suspended_runs,
                resumes_suspended=resumes_suspended,
            )
        except RunAdmissionRefused as refused:
            refusal = _RUN_REFUSALS.get(refused.reason, SdkError)
            raise refusal(f"{MODULE}: run: {refused.reason}: {refused.detail}") from refused
        with self._run_tasks_lock:
            self._run_tasks[identity.key] = _current_task()
        return identity

    def _unclaim_run(self, identity: RunIdentity) -> None:
        with self._run_tasks_lock:
            if self._run_tasks.pop(identity.key, None) is not None or not self._run_tasks:
                self._run_ended()
        scope = self._open_runs.peek(identity.key)
        if scope is not None and not scope.suspended:
            self._open_runs.retire(identity.key)
        journal = self._security.journal
        if isinstance(journal, InMemoryJournal):
            journal.discard_settled_calls(identity.key)

    def suspended_runs(self) -> tuple[str, ...]:
        return self._open_runs.suspended_external_ids()

    def abandon_suspended(self, external_id: str) -> bool:
        key = self._open_runs.suspended_key_of(external_id)
        if key is None:
            return False
        self._open_runs.retire(key)
        return True

    @asynccontextmanager
    async def run(
        self,
        external_id: str,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        *,
        closing_seconds: float = DEFAULT_CLOSING_SECONDS,
    ) -> AsyncIterator["Context"]:
        async with self._run_scope(external_id, principal, closing_seconds) as context:
            yield context

    _run_closers: tuple[Callable[[str], Awaitable[None]], ...] = ()
    _http_providers: Mapping[str, Any] = MappingProxyType({})

    def add_run_closer(self, closer: Callable[[str], Awaitable[None]]) -> None:
        self._run_closers = (*self._run_closers, closer)

    async def _close_run_resources(self, external_id: str) -> None:
        for closer in self._run_closers:
            try:
                await closer(external_id)
            except Exception:
                logging.getLogger(__name__).warning(
                    f"{MODULE}: run: '{external_id}': a run closer failed",
                    exc_info=True,
                )

    @asynccontextmanager
    async def _run_scope(
        self,
        external_id: str,
        principal: PrincipalContext,
        closing_seconds: float,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
        *,
        delegated: bool = False,
    ) -> AsyncIterator["Context"]:
        async with self._claimed_run_scope(
            external_id, principal, closing_seconds, entry, attributes, delegated=delegated
        ) as context:
            previous = enter_run(context._lifecycle)
            try:
                yield context
            finally:
                leave_run(context._lifecycle, previous)

    @asynccontextmanager
    async def _claimed_run_scope(
        self,
        external_id: str,
        principal: PrincipalContext,
        closing_seconds: float,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
        *,
        delegated: bool = False,
    ) -> AsyncIterator["Context"]:
        identity = self._claim_run(external_id, principal=principal, delegated=delegated)
        try:
            context = self._context(external_id, principal, identity)
            context._entry = entry
            opened = {
                **({} if entry is None else {ENTRY_ATTRIBUTE: entry}),
                **({} if self.profile is None else {PROFILE_ATTRIBUTE: self.profile.name}),
                **(attributes or {}),
            }
            await context._open_run(opened or None)
            failure: str | None = None
            in_flight: BaseException | None = None
            try:
                yield context
            except BaseException as error:
                failure, in_flight = failure_reason(error), error
                raise
            finally:
                await context._finish(failure, closing_seconds, in_flight)
        finally:
            try:
                await self._close_run_resources(external_id)
            finally:
                self._unclaim_run(identity)

    def analysis_configuration(self) -> AnalysisSnapshot:
        return AnalysisSnapshot(
            verifier_dimensions=frozenset(self.verifiers),
            required_dimensions=self.release_policy.required_dimensions,
            registered_routes=self.kernel.registered_routes(),
            registry=KnownDimensions(self._registry.known_dimensions()),
        )


def _require_drain_seconds(seconds: float) -> None:
    number = not isinstance(seconds, bool) and isinstance(seconds, int | float)
    if not number or not math.isfinite(seconds) or seconds < 0:
        raise SdkError(
            f"{MODULE}: aclose: drain_seconds must be a finite number of seconds, zero or more"
        )


def _current_task() -> "asyncio.Task[Any] | None":
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


def _attribute_of(target: object, name: str) -> object:
    try:
        return getattr(target, name, None)
    except Exception:  # noqa: BLE001 -- an attribute that cannot be read is treated as absent
        return None


def _audit_path_writable(sink: object) -> bool:
    path = _attribute_of(sink, "path")
    if not isinstance(path, (str, os.PathLike)):
        return True
    target = Path(path)
    if target.exists():
        return target.is_file() and os.access(target, os.W_OK)
    parent = target.parent
    return parent.is_dir() and os.access(parent, os.W_OK | os.X_OK)


def _flag_of(target: object, name: str) -> bool:
    return _attribute_of(target, name) is True


def _unresolvable(
    effect_id: str, state: EffectState | None, why: str, certainty: EffectCertainty
) -> EffectIdConflict:
    name = "not readable" if state is None else state.value
    return EffectIdConflict(
        f"{MODULE}: resolve_effect: effect '{effect_id}' in state {name} "
        f"(certainty: {certainty.value}) was not changed: {why}",
        effect_id=effect_id,
        state=state,
        certainty=certainty.value,
    )


def _warn_unrequired_verifiers(
    verifiers: Sequence[Verifier], agents: Sequence[Callable[..., Any]], required: frozenset[str]
) -> None:
    demanded = set(required)
    for agent in agents:
        spec = node_spec_of(agent)
        if spec is not None:
            demanded.update(spec.requires)
    for verifier in verifiers:
        if verifier.dimension_id not in demanded:
            warnings.warn(
                f"{MODULE}: development: verifier '{verifier.verifier_id}' "
                f"(dimension '{verifier.dimension_id}') is never required, so release will "
                "not run it; pass require=[...] or declare it with @agent(requires=[...])",
                SdkWarning,
                stacklevel=3,
            )
