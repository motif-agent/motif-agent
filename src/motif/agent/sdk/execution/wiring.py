import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from motif.agent._internal.runtime.effects.managed import ManagedEffect
from motif.agent._internal.runtime.labels import DisclosureRule, LabelAuthority, LabelTracker
from motif.agent._internal.runtime.mediation import Kernel
from motif.agent._internal.runtime.receipts import ReceiptAuthority
from motif.agent._internal.runtime.release import ReleaseGate
from motif.agent._internal.runtime.runs.run_identity import OpenRuns, RunSequence
from motif.agent.kernel.clock import Clock
from motif.agent.kernel.digest import canonical_json, snapshot_of
from motif.agent.kernel.dimensions import AssuranceRegistry
from motif.agent.kernel.effects.state import RecoveryMode
from motif.agent.kernel.evidence import EvidenceView
from motif.agent.kernel.labels import Declassifier, Destination, SecurityLabel
from motif.agent.kernel.operation import Adapter, Operation, OperationKind, Route, Rule
from motif.agent.kernel.policy.codec import layer_to_json
from motif.agent.kernel.policy.layers import PolicyLayer
from motif.agent.kernel.receipts import declared_evidence_use
from motif.agent.kernel.signing import HmacVerifier, SignatureVerifier, Signer
from motif.agent.platform.clock import wall_clock
from motif.agent.ports.verification import DiagnosticRecords, RevocationView, Verifier
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of, route_text
from motif.agent.sdk.agents.policy_scope import (
    AgentPolicyScope,
    PolicyScopeMode,
    agent_layers_of,
    build_agent_scope,
    require_policy_scope_mode,
    warn_when_union_mixes_requirements,
)
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.audit.observation import ResultObserver
from motif.agent.sdk.errors import SdkError, SdkWarning
from motif.agent.sdk.execution.development import FaultyTransport, VirtualClock
from motif.agent.sdk.execution.limits import RuntimeLimits
from motif.agent.sdk.execution.providers import ProviderClients
from motif.agent.sdk.profile import Profile
from motif.agent.sdk.release.verification import RELEASE_TARGET
from motif.agent.sdk.security.assembly import SecurityAssembly
from motif.agent.sdk.security.config import (
    OUTBOUND_SOURCE_KINDS,
    SecurityConfig,
    SecurityConfigurationError,
    SecurityPosture,
    SigningPath,
)
from motif.agent.sdk.security.signing import HmacSigner, LabelIssuer, ReceiptIssuer, identity_of
from motif.agent.sdk.security.validation import DISCLOSURE_KINDS

if TYPE_CHECKING:
    from motif.agent.sdk.agents.registered import Registered

MODULE = "sdk/execution/wiring.py"

LOCAL_ISSUER = "local-authority"
LOCAL_POLICY_VERSION = "local-policy"
LOCAL_LABEL_ISSUER = "local-label-authority"
RECEIPT_TTL = timedelta(minutes=5)
PERMIT_TTL = timedelta(seconds=30)


@dataclass(frozen=True)
class RuntimeComponents:
    adapters: Mapping[Route, object]
    verifiers: tuple[Verifier, ...]
    policy_layers: tuple[PolicyLayer, ...]
    agents: tuple[Callable[..., Any], ...] = ()
    registered: tuple["Registered[..., Any]", ...] = ()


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


def assemble_adapters(
    adapters: Mapping[Route, Adapter],
    assembly: SecurityAssembly,
    *,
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


def _registered_routes(
    registered: Sequence["Registered[..., Any]"],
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


def with_agent_layers(
    config: SecurityConfig,
    policy_layers: Sequence[PolicyLayer] | None,
    agents: Sequence[Callable[..., Any]],
) -> list[PolicyLayer] | None:
    layers = agent_layers_of(agents)
    if config.policy_holder is not None or (policy_layers is None and not layers):
        return None if policy_layers is None else list(policy_layers)
    return [*(policy_layers or ()), *layers.values()]


def resolve_agent_scope(
    mode: PolicyScopeMode,
    config: SecurityConfig,
    registry: AssuranceRegistry,
    *,
    policy_layers: Sequence[PolicyLayer] | None,
    agents: Sequence[Callable[..., Any]],
) -> AgentPolicyScope | None:
    if mode != "agent":
        return None
    if config.policy_holder is not None:
        raise SecurityConfigurationError(
            f"{MODULE}: policy_scope: 'agent' needs static policy layers; the signed "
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


def group_by_dimension(verifiers: Sequence[Verifier]) -> dict[str, tuple[Verifier, ...]]:
    seen: set[tuple[str, str, str]] = set()
    grouped: dict[str, list[Verifier]] = {}
    for verifier in verifiers:
        identity = identity_of(verifier)
        if identity in seen:
            raise SdkError(f"{MODULE}: verifiers: duplicate registration of {identity}")
        seen.add(identity)
        grouped.setdefault(verifier.dimension_id, []).append(verifier)
    return {dimension_id: tuple(group) for dimension_id, group in grouped.items()}


def receipt_services(
    assembly: SecurityAssembly,
    verifiers: Sequence[Verifier],
    *,
    clock: Clock,
    policy_version: str,
    diagnostic_records: DiagnosticRecords | None,
    open_runs: OpenRuns,
    max_evidence_records: int,
    evidence_view: EvidenceView | None,
    revocations: RevocationView | None,
) -> tuple[ReceiptAuthority, ReceiptIssuer]:
    qualified = frozenset(identity_of(v) for v in verifiers)
    evidence_blind = frozenset(identity_of(v) for v in verifiers if not declared_evidence_use(v))
    signer, receipt_verifier = _signing_pair(
        assembly.receipt_signing, in_use=assembly.receipts_in_use
    )
    authority = ReceiptAuthority(
        issuer_id=LOCAL_ISSUER,
        verifier=receipt_verifier,
        clock=clock,
        qualified=qualified,
        policy_version=policy_version,
        revocations=revocations,
        evidence_view=evidence_view,
        open_runs=open_runs,
        max_evidence_records=max_evidence_records,
        evidence_blind=evidence_blind,
    )
    issuer = ReceiptIssuer(
        LOCAL_ISSUER,
        signer,
        authority,
        clock,
        ttl=RECEIPT_TTL,
        policy_version=policy_version,
        qualified=qualified,
        diagnostic_records=diagnostic_records,
        evidence_blind=evidence_blind,
    )
    return authority, issuer


def label_services(
    assembly: SecurityAssembly, declassifiers: Mapping[str, Declassifier], open_runs: OpenRuns
) -> tuple[LabelAuthority, LabelIssuer]:
    label_signer, label_verifier = _signing_pair(
        assembly.label_signing, in_use=assembly.labels_in_use
    )
    labels = LabelAuthority(LOCAL_LABEL_ISSUER, label_verifier, declassifiers, open_runs=open_runs)
    return labels, LabelIssuer(LOCAL_LABEL_ISSUER, label_signer, labels)


@dataclass(frozen=True)
class LocalSettings:
    """The arguments of Runtime.local after defaults and checks, before any object is built."""

    config: SecurityConfig
    policy_scope: PolicyScopeMode
    clock: Clock
    verifiers: tuple[Verifier, ...]
    grouped: dict[str, tuple[Verifier, ...]]
    adapters: Mapping[Route, Adapter]
    recovery: Mapping[Route, RecoveryMode]
    layers: list[PolicyLayer] | None
    agent_scope: AgentPolicyScope | None

    @property
    def policy_version(self) -> str:
        return local_policy_version(self.layers)


def resolve_local_settings(
    *,
    registry: AssuranceRegistry,
    verifiers: Sequence[Verifier],
    security: SecurityConfig | None,
    policy_layers: Sequence[PolicyLayer] | None,
    policy_scope: PolicyScopeMode | None,
    clock: Clock | None,
    adapters: Mapping[Route, Adapter] | None,
    recovery: Mapping[Route, RecoveryMode] | None,
    agents: Sequence[Callable[..., Any]],
    registered: Sequence["Registered[..., Any]"],
) -> LocalSettings:
    config = security if security is not None else SecurityConfig()
    if policy_scope is None:
        policy_scope = "union" if config.policy_holder is not None else "agent"
    require_policy_scope_mode(policy_scope)
    resolved_clock = resolve_clock(clock, config)
    grouped = group_by_dimension(verifiers)
    resolved_adapters, resolved_recovery = resolve_routes(adapters, recovery, registered)
    layers = with_agent_layers(config, policy_layers, agents)
    agent_scope = resolve_agent_scope(
        policy_scope, config, registry, policy_layers=policy_layers, agents=agents
    )
    if policy_scope == "union" and config.policy_holder is None:
        warn_when_union_mixes_requirements(agents)
    return LocalSettings(
        config=config,
        policy_scope=policy_scope,
        clock=resolved_clock,
        verifiers=tuple(verifiers),
        grouped=grouped,
        adapters=resolved_adapters,
        recovery=resolved_recovery,
        layers=layers,
        agent_scope=agent_scope,
    )


@dataclass(frozen=True)
class MediationParts:
    """The kernel and the label services it consults, built together for one runtime."""

    kernel: Kernel
    tracker: LabelTracker
    labels: LabelAuthority
    label_issuer: LabelIssuer
    disclosure: DisclosureRule | None


def assemble_mediation(
    settings: LocalSettings,
    assembly: SecurityAssembly,
    emitter: AuditEmitter,
    open_runs: OpenRuns,
    *,
    rules: Sequence[Rule],
    destinations: Mapping[str, Destination] | None,
    declassifiers: Mapping[str, Declassifier] | None,
    source_labels: Mapping[Route, SecurityLabel] | None,
    transport: FaultyTransport,
    limits: RuntimeLimits,
    profile: Profile | None,
) -> MediationParts:
    labels, label_issuer = label_services(assembly, declassifiers or {}, open_runs)
    tracker = LabelTracker(open_runs=open_runs)
    disclosure = disclosure_rule(destinations, tracker, labels)
    kernel = Kernel(
        adapters=assemble_adapters(
            settings.adapters,
            assembly,
            transport=transport,
            emitter=emitter,
            tracker=tracker,
            source_labels=source_labels or {},
        ),
        rules=(*assembly.rules(), *(() if disclosure is None else (disclosure,)), *rules),
        clock=settings.clock,
        permit_ttl=PERMIT_TTL,
        execution_guards=assembly.guards(),
        open_runs=open_runs,
        max_outstanding_permits=limits.max_outstanding_permits,
        payload_guards=() if profile is None else profile.guards(),
    )
    return MediationParts(kernel, tracker, labels, label_issuer, disclosure)


@dataclass(frozen=True)
class RuntimeParts:
    """Everything Runtime.local assembles; a Runtime is built from this and nothing else."""

    settings: LocalSettings
    assembly: SecurityAssembly
    emitter: AuditEmitter
    authority: ReceiptAuthority
    issuer: ReceiptIssuer
    mediation: MediationParts
    effects: ManagedEffect
    gate: ReleaseGate
    open_runs: OpenRuns
    registry: AssuranceRegistry
    components: RuntimeComponents
    source_labels: Mapping[Route, SecurityLabel]
    result_observers: tuple[ResultObserver, ...]
    limits: RuntimeLimits
    run_sequence: RunSequence | None
    allow_agent_cycles: bool
    require_released_returns: bool
    profile: Profile | None
    providers: ProviderClients


def resolve_clock(clock: Clock | None, config: SecurityConfig) -> Clock:
    if clock is None:
        clock = wall_clock if config.posture is SecurityPosture.SECURE else VirtualClock()
    if clock().tzinfo is None:
        raise SdkError(f"{MODULE}: clock: must return a time-zone-aware datetime")
    return clock


def resolve_routes(
    adapters: Mapping[Route, Adapter] | None,
    recovery: Mapping[Route, RecoveryMode] | None,
    registered: Sequence["Registered[..., Any]"],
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


def disclosure_rule(
    destinations: Mapping[str, Destination] | None,
    tracker: LabelTracker,
    labels: LabelAuthority,
) -> DisclosureRule | None:
    if destinations is None:
        return None
    return DisclosureRule(
        tracker,
        labels,
        {RELEASE_TARGET: Destination(RELEASE_TARGET, SecurityLabel()), **destinations},
        DISCLOSURE_KINDS,
        public_when_undeclared=OUTBOUND_SOURCE_KINDS,
    )


def warn_unrequired_verifiers(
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


__all__ = ["RuntimeComponents"]
