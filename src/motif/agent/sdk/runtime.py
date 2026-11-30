import asyncio
import copy
import functools
import json
import logging
import re
import uuid
import warnings
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Coroutine,
    Iterable,
    Mapping,
    Sequence,
)
from contextlib import AbstractContextManager, asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Concatenate, Self

from motif.agent.core.audit import AuditEventType, AuditSink, EventObserver, TraceLink
from motif.agent.core.bundle import layer_to_json
from motif.agent.core.clock import Clock
from motif.agent.core.digest import Snapshot, canonical_json, snapshot_of
from motif.agent.core.effects import (
    EffectJournal,
    EffectOutcome,
    EffectState,
    ManagedEffect,
    RecoveryMode,
)
from motif.agent.core.kernel import (
    DEFAULT_MAX_OUTSTANDING_PERMITS,
    Adapter,
    Kernel,
    MediationDenied,
    Operation,
    OperationKind,
    Route,
    Rule,
)
from motif.agent.core.labels import (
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
from motif.agent.core.permission_value import Permission
from motif.agent.core.policy import PolicyLayer
from motif.agent.core.principal import PrincipalContext, PrincipalRef
from motif.agent.core.receipt import (
    DEFAULT_MAX_EVIDENCE_RECORDS,
    Diagnostic,
    DiagnosticRecords,
    Receipt,
    ReceiptAuthority,
    ReceiptSetRefused,
    SealedReceiptSet,
    Verdict,
    VerificationCalls,
    Verifier,
)
from motif.agent.core.registry import AssuranceRegistry
from motif.agent.core.release import (
    UNAUTHENTICATED_REASON_PREFIX,
    ReleaseDecision,
    ReleaseGate,
    ReleasePolicy,
    ReleaseResult,
)
from motif.agent.core.run_identity import (
    ExternalRunId,
    OpenRuns,
    RunAdmissionRefused,
    RunIdentity,
    RunSequence,
)
from motif.agent.core.signing import HmacVerifier, SignatureVerifier, Signer
from motif.agent.sdk._run_lifecycle import RunLifecycle
from motif.agent.sdk._run_lifecycle import RunNotActive as RunNotActive
from motif.agent.sdk.adapters import JsonFunction
from motif.agent.sdk.analysis import AnalysisSnapshot, KnownDimensions
from motif.agent.sdk.audit import (
    AUDIT_UNAVAILABLE,
    RUN_EVENTS,
    RUN_IDENTITY_ATTRIBUTE,
    AuditEmitter,
    AuditWriteFailed,
    OperationAudit,
)
from motif.agent.sdk.authoring import HmacSigner, LabelIssuer, ReceiptIssuer
from motif.agent.sdk.development import (
    DEVELOPMENT_LAYER,
    FaultProfile,
    FaultyTransport,
    Fidelity,
    VirtualClock,
    declared_registry,
    development_adapters,
)
from motif.agent.sdk.errors import SdkError as SdkError
from motif.agent.sdk.errors import SdkWarning
from motif.agent.sdk.nodes import NodeKind, node_spec_of, route_text
from motif.agent.sdk.observation import ResultKind, ResultObservation, ResultObserver
from motif.agent.sdk.security import (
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
from motif.agent.sdk.security_report import build_security_report

LOCAL_ISSUER = "local-authority"
LOCAL_POLICY_VERSION = "local-policy"
LOCAL_LABEL_ISSUER = "local-label-authority"
PERMIT_TTL = timedelta(seconds=30)
RECEIPT_TTL = timedelta(minutes=5)


def wall_clock() -> datetime:
    return datetime.now(UTC)


RELEASE_TARGET = "release"
EFFECT_FAILED = "effect_failed"
UNKNOWN_OUTCOME = "unknown_outcome"
COMPLETED = "completed"
POLICY_CHANGED = "policy_changed"
CANCELLED = "cancelled"
RELEASE_POLICY_UNAVAILABLE = "release_policy_unavailable"
UNENFORCED_REASON_PREFIX = "unenforced:"
ENFORCED_ATTRIBUTE = "enforced"
ENTRY_ATTRIBUTE = "entry"
SHORTFALL_REASON_PREFIXES = (
    "failed:",
    "unknown:",
    "missing_receipt:",
    "insufficient_assurance:",
    "human_review:",
)
MAX_RELEASE_EVALUATIONS = 3
ANNOTATION_CODE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
MAX_BLOCK_ANNOTATIONS = 8
RESERVED_ANNOTATIONS = frozenset({"role"})


def failure_reason(error: BaseException) -> str:
    return CANCELLED if isinstance(error, asyncio.CancelledError) else type(error).__name__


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
        raise SdkError(f"sdk/runtime.py: {self._feature}: not in use; no signing key is configured")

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
        raise SdkError(f"sdk/runtime.py: {name}: {clashing} are also declared by a @register")
    return {**declared, **decorated}


def _registered_routes(
    registered: Sequence[Any],
) -> tuple[dict[Route, Adapter], dict[Route, RecoveryMode]]:
    adapters: dict[Route, Adapter] = {}
    recovery: dict[Route, RecoveryMode] = {}
    for function in registered:
        spec = node_spec_of(function)
        if spec is None or spec.kind is not NodeKind.REGISTERED or spec.route is None:
            raise SdkError(
                f"sdk/runtime.py: registered: {function!r} is not decorated with @register"
            )
        if spec.route in adapters:
            raise SdkError(
                f"sdk/runtime.py: registered: {route_text(spec.route)} is registered twice"
            )
        adapters[spec.route] = function.adapter
        if function.recovery is not None:
            recovery[spec.route] = function.recovery
    return adapters, recovery


def _with_agent_layers(
    config: SecurityConfig,
    policy_layers: Sequence[PolicyLayer] | None,
    agents: Sequence[Callable[..., Any]],
) -> list[PolicyLayer] | None:
    layers: dict[str, PolicyLayer] = {}
    for agent in agents:
        spec = node_spec_of(agent)
        if spec is None or spec.kind is not NodeKind.AGENT:
            raise SdkError(f"sdk/runtime.py: agents: {agent!r} is not decorated with @agent")
        name = f"agent:{spec.node_id}"
        layers[name] = PolicyLayer(name, required_dimensions=frozenset(spec.requires))
    if config.policy_holder is not None or (policy_layers is None and not layers):
        return None if policy_layers is None else list(policy_layers)
    return [*(policy_layers or ()), *layers.values()]


def local_policy_version(layers: Sequence[PolicyLayer] | None) -> str:
    if not layers:
        return LOCAL_POLICY_VERSION
    composition = sorted((layer_to_json(layer) for layer in layers), key=canonical_json)
    return f"{LOCAL_POLICY_VERSION}:{snapshot_of(composition).digest[:16]}"


def _identity_of(verifier: Verifier) -> tuple[str, str, str]:
    return (verifier.verifier_id, verifier.verifier_version, verifier.dimension_id)


def _group_by_dimension(verifiers: Sequence[Verifier]) -> dict[str, tuple[Verifier, ...]]:
    seen: set[tuple[str, str, str]] = set()
    grouped: dict[str, list[Verifier]] = {}
    for verifier in verifiers:
        identity = _identity_of(verifier)
        if identity in seen:
            raise SdkError(f"sdk/runtime.py: verifiers: duplicate registration of {identity}")
        seen.add(identity)
        grouped.setdefault(verifier.dimension_id, []).append(verifier)
    return {dimension_id: tuple(group) for dimension_id, group in grouped.items()}


def combine_verdicts(verdicts: Sequence[Verdict]) -> Verdict:
    if Verdict.FAIL in verdicts:
        return Verdict.FAIL
    if Verdict.UNKNOWN in verdicts:
        return Verdict.UNKNOWN
    if Verdict.NOT_APPLICABLE in verdicts:
        return Verdict.NOT_APPLICABLE
    return Verdict.PASS


DEFAULT_MAX_OPEN_RUNS = 1024
DEFAULT_MAX_SUSPENDED_RUNS = 1024
DEFAULT_CLOSING_SECONDS = 30.0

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


NODE_SCOPE_DENIAL = "node_scope"


@dataclass(frozen=True)
class RuntimeLimits:
    max_open_runs: int = DEFAULT_MAX_OPEN_RUNS
    max_suspended_runs: int = DEFAULT_MAX_SUSPENDED_RUNS
    max_outstanding_permits: int = DEFAULT_MAX_OUTSTANDING_PERMITS
    max_evidence_records: int = DEFAULT_MAX_EVIDENCE_RECORDS

    def __post_init__(self) -> None:
        if self.max_open_runs < 1:
            raise SdkError("sdk/runtime.py: max_open_runs: must be at least 1")
        if self.max_suspended_runs < 1:
            raise SdkError("sdk/runtime.py: max_suspended_runs: must be at least 1")


def _resolve_clock(clock: Clock | None, config: SecurityConfig) -> Clock:
    if clock is None:
        clock = wall_clock if config.posture is SecurityPosture.SECURE else VirtualClock()
    if clock().tzinfo is None:
        raise SdkError("sdk/runtime.py: clock: must return a time-zone-aware datetime")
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
                f"sdk/runtime.py: recovery: {route_text(route)} is not a tool call; "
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
        limits: RuntimeLimits = RuntimeLimits(),
        run_sequence: RunSequence | None = None,
        open_runs: OpenRuns,
    ) -> None:
        self._max_open_runs = limits.max_open_runs
        self._max_suspended_runs = limits.max_suspended_runs
        self._run_sequence = run_sequence or RunSequence()
        self._open_runs = open_runs
        if result_observers and security.posture is SecurityPosture.SECURE:
            raise SecurityConfigurationError(
                "sdk/runtime.py: result_observers: block results and release candidates "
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
            dimension_id: tuple(group) for dimension_id, group in verifiers.items()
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
        audit: AuditSink | None = None,
        observers: Sequence[EventObserver] = (),
        result_observers: Sequence[ResultObserver] = (),
        trace_link: TraceLink | None = None,
        agents: Sequence[Callable[..., Any]] = (),
        registered: Sequence[Any] = (),
        diagnostic_records: DiagnosticRecords | None = None,
        limits: RuntimeLimits = RuntimeLimits(),
        run_sequence: RunSequence | None = None,
    ) -> "Runtime":
        config = security if security is not None else SecurityConfig()
        clock = _resolve_clock(clock, config)
        grouped = _group_by_dimension(verifiers)
        adapters, recovery = _resolve_routes(adapters, recovery, registered)
        layers = _with_agent_layers(config, policy_layers, agents)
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
                kernel, assembly.journal, recovery, on_transition=emitter.effect_transitioned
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
        audit: AuditSink | None = None,
        require: Iterable[str] = (),
        revisable: Iterable[str] = (),
        enforce: bool = True,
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
        return cls.local(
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
        )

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

    def release_state(self) -> tuple[str, ReleaseBasis]:
        return self.policy_version, self._security.release_basis()

    def permission_denial(self, permission: Permission) -> str | None:
        return self._security.permission_denial(permission)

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
                "sdk/runtime.py: receipts: not in use; register a verifier and configure receipt "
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
                "sdk/runtime.py: labels: not in use; declare destinations, declassifiers or "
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

    def _claim_run(
        self,
        external_id: str,
        *,
        resumes_suspended: bool = False,
        started_at: datetime | None = None,
    ) -> RunIdentity:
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
            raise SdkError(f"sdk/runtime.py: run: {refused.reason}: {refused.detail}") from refused
        return identity

    def _unclaim_run(self, identity: RunIdentity) -> None:
        scope = self._open_runs.peek(identity.key)
        if scope is not None and not scope.suspended:
            self._open_runs.retire(identity.key)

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

    @asynccontextmanager
    async def _run_scope(
        self,
        external_id: str,
        principal: PrincipalContext,
        closing_seconds: float,
        entry: str | None = None,
    ) -> AsyncIterator["Context"]:
        identity = self._claim_run(external_id)
        try:
            context = self._context(external_id, principal, identity)
            context._entry = entry
            context._open_run(None if entry is None else {ENTRY_ATTRIBUTE: entry})
            failure: str | None = None
            try:
                yield context
            except asyncio.CancelledError:
                failure = CANCELLED
                raise
            except Exception as error:
                failure = type(error).__name__
                raise
            finally:
                await context._finish(failure, closing_seconds)
        finally:
            self._unclaim_run(identity)

    def analysis_configuration(self) -> AnalysisSnapshot:
        return AnalysisSnapshot(
            verifier_dimensions=frozenset(self.verifiers),
            required_dimensions=self.release_policy.required_dimensions,
            registered_routes=self.kernel.registered_routes(),
            registry=KnownDimensions(self._registry.known_dimensions()),
        )


def _new_operation_id() -> str:
    return uuid.uuid4().hex


@dataclass
class _RunAudit:
    started: bool = False


def leased[C: Context, **P, R](
    method: Callable[Concatenate[C, P], Coroutine[Any, Any, R]],
) -> Callable[Concatenate[C, P], Coroutine[Any, Any, R]]:
    async def guarded(self: C, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._lifecycle.lease():
            return await method(self, *args, **kwargs)

    functools.update_wrapper(guarded, method)
    return guarded


def _active[**P, R](
    method: Callable[Concatenate["Context", P], R],
) -> Callable[Concatenate["Context", P], R]:
    def guarded(self: "Context", /, *args: P.args, **kwargs: P.kwargs) -> R:
        self._lifecycle.require_active()
        return method(self, *args, **kwargs)

    functools.update_wrapper(guarded, method)
    return guarded


@dataclass(frozen=True)
class _ReleaseJudgement:
    result: ReleaseResult
    basis: ReleaseBasis
    policy_version: str


def _blocked_by(basis: ReleaseBasis) -> ReleaseResult:
    return ReleaseResult(ReleaseDecision.BLOCK, None, basis.denial or RELEASE_POLICY_UNAVAILABLE)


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
                f"sdk/runtime.py: development: verifier '{verifier.verifier_id}' "
                f"(dimension '{verifier.dimension_id}') is never required, so release will "
                "not run it; pass require=[...] or declare it with @agent(requires=[...])",
                SdkWarning,
                stacklevel=3,
            )


def _is_shortfall(result: ReleaseResult) -> bool:
    if result.decision is ReleaseDecision.RELEASE:
        return False
    return result.reason.startswith(SHORTFALL_REASON_PREFIXES)


def _released_unenforced(judged: ReleaseResult, subject: Snapshot) -> ReleaseResult:
    return ReleaseResult(
        ReleaseDecision.RELEASE,
        subject.content,
        UNENFORCED_REASON_PREFIX + judged.reason,
        judged.diagnostics,
        unenforced=judged.decision,
    )


def _run_decision(output: Any) -> str:
    return output.decision.value if isinstance(output, ReleaseResult) else COMPLETED


class Context:
    def __init__(
        self, runtime: Runtime, identity: RunIdentity, principal: PrincipalContext
    ) -> None:
        self._runtime = runtime
        self._identity = identity
        self._run_id = identity.key
        self._principal = principal
        self._receipts: list[Receipt] = []
        self._scope_operation_id: str | None = None
        self._node_id: str | None = None
        self._agent_id: str | None = None
        self._annotations: dict[str, str] | None = None
        self._call_scopes: tuple[frozenset[Route], ...] = ()
        self._entry: str | None = None
        self._run_audit = _RunAudit()
        self._lifecycle = RunLifecycle(identity.external.external_id)

    @property
    def run_id(self) -> str:
        return self._identity.external.external_id

    @property
    def last_release(self) -> ReleaseResult | None:
        return self._lifecycle.last_release

    @property
    def principal(self) -> PrincipalContext:
        return self._principal

    @property
    def scope_operation_id(self) -> str | None:
        return self._scope_operation_id

    @property
    def node_id(self) -> str | None:
        return self._node_id

    @property
    def agent_id(self) -> str | None:
        return self._agent_id

    def scoped(self, operation_id: str, *, node_id: str | None = None) -> Self:
        if not operation_id:
            raise SdkError("sdk/runtime.py: scoped: operation_id must be non-empty")
        child = copy.copy(self)
        child._scope_operation_id = operation_id
        if node_id is not None:
            child._node_id = node_id
        return child

    def _observe_result(self, kind: ResultKind, value: Any, **fields: Any) -> None:
        for observer in self._runtime.result_observers:
            try:
                observation = ResultObservation(
                    kind,
                    self.run_id,
                    copy.deepcopy(value),
                    agent_id=self._agent_id,
                    node_id=self._node_id,
                    **fields,
                )
                observer.observe_result(observation)
            except Exception:
                logging.getLogger(__name__).warning(
                    "sdk/runtime.py: result observer failed", exc_info=True
                )

    @_active
    def annotate(self, name: str, value: str) -> None:
        held = self._annotations
        if held is None:
            raise SdkError("sdk/runtime.py: annotate: is only available inside a @block")
        codes = isinstance(name, str) and isinstance(value, str)
        if not codes or not ANNOTATION_CODE.fullmatch(name) or not ANNOTATION_CODE.fullmatch(value):
            raise SdkError("sdk/runtime.py: annotate: name and value must be short lowercase codes")
        if name in RESERVED_ANNOTATIONS:
            raise SdkError(f"sdk/runtime.py: annotate: '{name}' is reserved")
        if name not in held and len(held) >= MAX_BLOCK_ANNOTATIONS:
            raise SdkError(
                f"sdk/runtime.py: annotate: a block holds at most {MAX_BLOCK_ANNOTATIONS}"
            )
        held[name] = value

    def _for_agent(self, agent_id: str, *, node_id: str | None = None) -> Self:
        child = copy.copy(self)
        child._agent_id = agent_id
        if node_id is not None:
            child._node_id = node_id
        return child

    def _within(self, calls: frozenset[Route] | None) -> Self:
        if calls is None:
            return self
        child = copy.copy(self)
        child._call_scopes = (*self._call_scopes, calls)
        return child

    def _outside_call_scopes(self) -> Self:
        child = copy.copy(self)
        child._call_scopes = ()
        return child

    def _require_in_scope(self, operation: Operation) -> None:
        if any(operation.route not in scope for scope in self._call_scopes):
            raise MediationDenied(NODE_SCOPE_DENIAL)

    async def _refuse_out_of_scope(self, operation: Operation, effect_id: str) -> None:
        if all(operation.route in scope for scope in self._call_scopes):
            return

        async def refuse() -> EffectOutcome:
            raise MediationDenied(NODE_SCOPE_DENIAL)

        await self._audited_effect(operation, effect_id, refuse)

    def _require_permission(self, permission: Permission) -> None:
        denial = self._runtime.permission_denial(permission)
        if denial is None:
            return
        self._audit(
            AuditEventType.OPERATION_DENIED,
            operation_id=_new_operation_id(),
            parent_operation_id=self._scope_operation_id,
            target=f"permission:{permission.resource}.{permission.action}",
            reason_code=denial,
        )
        raise MediationDenied(denial)

    def _at_node(self, node_id: str) -> Self:
        child = copy.copy(self)
        child._node_id = node_id
        return child

    def _trace_scope(self, unit_id: str | None = None) -> AbstractContextManager[None]:
        return self._runtime.audit.trace_scope(self.run_id, unit_id or self.run_id)

    def _audit(self, event_type: AuditEventType, **fields: Any) -> None:
        if event_type is not AuditEventType.RUN_STARTED:
            self._open_run()
        if event_type in RUN_EVENTS:
            fields["attributes"] = {
                **(fields.get("attributes") or {}),
                RUN_IDENTITY_ATTRIBUTE: self._identity.trail_text,
            }
        self._runtime.audit.emit(
            event_type,
            self.run_id,
            agent_id=self._agent_id,
            principal_id=self._principal.requester.id,
            node_id=self._node_id,
            **fields,
        )

    def _open_run(self, attributes: Mapping[str, str] | None = None) -> bool:
        if self._run_audit.started:
            return False
        self._audit(AuditEventType.RUN_STARTED, attributes=attributes)
        self._run_audit.started = True
        return True

    def _close_run(self, output: Any = None, *, failure: str | None = None) -> None:
        lifecycle = self._lifecycle
        if lifecycle.finished:
            return
        lifecycle.begin_closing()
        try:
            if failure is not None:
                self._audit(AuditEventType.RUN_FAILED, reason_code=failure)
            else:
                self._audit(AuditEventType.RUN_COMPLETED, decision=_run_decision(output))
        except AuditWriteFailed:
            lifecycle.end(recorded=False)
            self._runtime._open_runs.suspend(self._identity.key)
            self._release_run_references()
            raise
        lifecycle.end(recorded=True)
        self._runtime._open_runs.retire(self._identity.key)
        self._release_run_references()

    def _release_run_references(self) -> None:
        self._receipts.clear()
        self._lifecycle.last_release = None

    async def _finish(self, failure: str | None, closing_seconds: float) -> None:
        lifecycle = self._lifecycle
        if lifecycle.finished:
            return
        lifecycle.begin_closing()
        await lifecycle.drain(closing_seconds)
        self._close_run(lifecycle.last_release, failure=failure)

    def _operation_audit(self, operation: Operation) -> OperationAudit:
        return OperationAudit(
            run_id=self.run_id,
            operation_id=operation.operation_id,
            parent_operation_id=operation.parent_operation_id,
            agent_id=self._agent_id,
            node_id=self._node_id,
            principal_id=self._principal.requester.id,
        )

    def _audit_operation(
        self,
        event_type: AuditEventType,
        operation: Operation,
        *,
        reason_code: str | None = None,
        attributes: Mapping[str, str] | None = None,
        replayed: bool = False,
    ) -> None:
        self._audit(
            event_type,
            operation_id=operation.operation_id,
            parent_operation_id=operation.parent_operation_id,
            target=route_text(operation.route),
            reason_code=reason_code,
            attributes=attributes,
            replayed=replayed,
        )

    def _audit_effect_outcome(
        self, operation: Operation, outcome: EffectOutcome, effect_id: str, *, replayed: bool
    ) -> None:
        attributes = {"effect_id": effect_id, "effect_state": outcome.state.value}
        if outcome.state is EffectState.CONFIRMED:
            self._audit_operation(
                AuditEventType.OPERATION_COMPLETED,
                operation,
                attributes=attributes,
                replayed=replayed,
            )
            return
        reason = {EffectState.FAILED: EFFECT_FAILED, EffectState.UNKNOWN: UNKNOWN_OUTCOME}.get(
            outcome.state, outcome.state.value
        )
        self._audit_operation(
            AuditEventType.OPERATION_FAILED,
            operation,
            reason_code=reason,
            attributes=attributes,
            replayed=replayed,
        )

    @leased
    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome:
        payload = snapshot_of(value)
        operation = self._operation(OperationKind.TOOL_CALL, resource, action, payload)
        effects = self._runtime.effects

        async def dispatch() -> EffectOutcome:
            self._require_in_scope(operation)
            return await effects.run(operation, payload, effect_id=effect_id)

        return await self._audited_effect(operation, effect_id, dispatch)

    async def _audited_effect(
        self,
        operation: Operation,
        effect_id: str,
        dispatch: Callable[[], Awaitable[EffectOutcome]],
    ) -> EffectOutcome:
        self._open_run()
        attributes = {"effect_id": effect_id}
        with self._runtime.audit.operation(self._operation_audit(operation)) as unit:
            try:
                outcome = await dispatch()
            except MediationDenied as denial:
                self._audit_operation(
                    AuditEventType.OPERATION_DENIED,
                    operation,
                    reason_code=denial.reason,
                    attributes=attributes,
                )
                raise
            except AuditWriteFailed:
                raise
            except BaseException as error:
                self._audit_operation(
                    AuditEventType.OPERATION_FAILED,
                    operation,
                    reason_code=failure_reason(error),
                    attributes=attributes,
                )
                raise
        self._audit_effect_outcome(operation, outcome, effect_id, replayed=False)
        if unit.unrecorded:
            raise AuditWriteFailed(
                f"sdk/runtime.py: call: effect '{effect_id}' ended {outcome.state} but a "
                "transition was not recorded"
            )
        return outcome

    def _record_replayed(
        self, operation: Operation, outcome: EffectOutcome, effect_id: str
    ) -> None:
        self._audit_effect_outcome(operation, outcome, effect_id, replayed=True)

    @leased
    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any:
        if kind is OperationKind.TOOL_CALL:
            raise SdkError(
                f"sdk/runtime.py: invoke: tool call '{resource}.{action}' is not journaled "
                "through invoke; use ctx.call with an effect_id"
            )
        payload = snapshot_of(value)
        operation = self._operation(kind, resource, action, payload)
        kernel = self._runtime.kernel
        self._open_run()
        with self._runtime.audit.operation(self._operation_audit(operation)):
            try:
                self._require_in_scope(operation)
                permit = kernel.authorize(operation)
                content = await kernel.execute(permit.permit_id, payload)
            except MediationDenied as denial:
                self._audit_operation(
                    AuditEventType.OPERATION_DENIED, operation, reason_code=denial.reason
                )
                raise
            except BaseException as error:
                self._audit_operation(
                    AuditEventType.OPERATION_FAILED, operation, reason_code=failure_reason(error)
                )
                raise
        self._audit_operation(AuditEventType.OPERATION_COMPLETED, operation)
        return json.loads(content)

    def _operation(
        self, kind: OperationKind, resource: str, action: str, payload: Snapshot
    ) -> Operation:
        return Operation(
            kind=kind,
            principal=self._principal,
            resource=resource,
            action=action,
            payload_digest=payload.digest,
            run_id=self._run_id,
            operation_id=_new_operation_id(),
            parent_operation_id=self._scope_operation_id,
        )

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._runtime.release_policy

    @leased
    async def verify(
        self,
        dimension_id: str,
        value: Any,
        evidence: Sequence[Any] = (),
        *,
        verifier_id: str | None = None,
    ) -> Verdict:
        receipts = await self._verify_receipts(dimension_id, value, evidence, verifier_id)
        return combine_verdicts([receipt.verdict for receipt in receipts])

    async def _verify_with_codes(
        self, dimension_id: str, value: Any
    ) -> tuple[Verdict, tuple[str, ...]]:
        receipts = await self._verify_receipts(dimension_id, value)
        codes = tuple(
            diagnostic.code
            for receipt in receipts
            for diagnostic in self._runtime.diagnostics_of(receipt)
        )
        return combine_verdicts([receipt.verdict for receipt in receipts]), codes

    async def _verify_receipts(
        self,
        dimension_id: str,
        value: Any,
        evidence: Sequence[Any] = (),
        verifier_id: str | None = None,
    ) -> tuple[Receipt, ...]:
        verifiers = self._runtime.verifiers_for(dimension_id)
        if not verifiers:
            raise SdkError(f"sdk/runtime.py: verifier: none registered for '{dimension_id}'")
        if verifier_id is not None:
            verifiers = tuple(v for v in verifiers if v.verifier_id == verifier_id)
            if not verifiers:
                raise SdkError(
                    f"sdk/runtime.py: verifier: '{verifier_id}' is not registered "
                    f"for '{dimension_id}'"
                )
        subject = snapshot_of(value)
        evidence_snapshots = [snapshot_of(item) for item in evidence]
        receipts = tuple(
            [
                await self._issue_receipt(verifier, subject, evidence_snapshots)
                for verifier in verifiers
            ]
        )
        for receipt in receipts:
            self._remember_receipt(receipt)
        return receipts

    def _remember_receipt(self, receipt: Receipt) -> None:
        kept: list[Receipt] = []
        for held in self._receipts:
            if self._superseded_by(held, receipt):
                self._runtime.supersede_receipt(self._run_id, held, receipt)
            else:
                kept.append(held)
        self._receipts = [*kept, receipt]

    def _superseded_by(self, held: Receipt, newer: Receipt) -> bool:
        if held.tag == newer.tag:
            return False
        if held.subject_digest != newer.subject_digest:
            return False
        if held.verifier_identity != newer.verifier_identity:
            return False
        return held.verdict is Verdict.UNKNOWN or self._expired(held)

    def _expired(self, receipt: Receipt) -> bool:
        return self._runtime.clock() >= receipt.expires_at

    @leased
    async def release(self, value: Any) -> ReleaseResult:
        subject = snapshot_of(value)
        try:
            judgement = await self._judge_release(subject)
            judged = judgement.result
            unenforced = not self._runtime.release_enforced and _is_shortfall(judged)
            policy = judgement.basis.policy
            required = () if policy is None else sorted(policy.referenced_dimensions)
            attributes = {"required_dimensions": ",".join(required)}
            if unenforced:
                attributes[ENFORCED_ATTRIBUTE] = "false"
            if self._entry is not None:
                attributes[ENTRY_ATTRIBUTE] = self._entry
            self._audit(
                AuditEventType.RELEASE_DECIDED,
                parent_operation_id=self._scope_operation_id,
                target=RELEASE_TARGET,
                decision=judged.decision.value,
                reason_code=judged.reason,
                attributes=attributes,
                policy_version=judgement.policy_version,
            )
        except AuditWriteFailed:
            return ReleaseResult(ReleaseDecision.BLOCK, None, AUDIT_UNAVAILABLE)
        self._observe_result(
            ResultKind.RELEASE,
            value,
            parent_operation_id=self._scope_operation_id,
            decision=judged.decision.value,
            reason_code=judged.reason,
            diagnostic_codes=tuple(d.code for d in judged.diagnostics),
        )
        result = _released_unenforced(judged, subject) if unenforced else judged
        self._lifecycle.last_release = result
        return result

    async def _judge_release(self, subject: Snapshot) -> _ReleaseJudgement:
        version, basis = self._runtime.release_state()
        disclosure_denial = self._runtime.release_disclosure_denial(self._run_id, subject.digest)
        if disclosure_denial is not None:
            blocked = ReleaseResult(ReleaseDecision.BLOCK, None, disclosure_denial)
            return _ReleaseJudgement(blocked, basis, version)
        for _ in range(MAX_RELEASE_EVALUATIONS):
            policy = basis.policy
            if policy is None or basis.denial is not None:
                return _ReleaseJudgement(_blocked_by(basis), basis, version)
            if self._runtime.receipts_in_use:
                await self._issue_missing_receipts(subject, policy)
            judged = (version, basis)
            version, basis = self._runtime.release_state()
            if (version, basis) == judged:
                return _ReleaseJudgement(self._gate_release(subject, policy), basis, version)
        if basis.policy is None or basis.denial is not None:
            return _ReleaseJudgement(_blocked_by(basis), basis, version)
        changed = ReleaseResult(ReleaseDecision.BLOCK, None, POLICY_CHANGED)
        return _ReleaseJudgement(changed, basis, version)

    def _gate_release(self, subject: Snapshot, policy: ReleasePolicy) -> ReleaseResult:
        if not self._runtime.receipts_in_use:
            return self._runtime.gate.release(subject, (), policy)
        members = [r for r in self._receipts if r.subject_digest == subject.digest]
        try:
            sealed = self._runtime.seal_receipts(self._run_id, subject.digest, members)
        except ReceiptSetRefused as refusal:
            reason = UNAUTHENTICATED_REASON_PREFIX + refusal.reason
            return ReleaseResult(ReleaseDecision.ABSTAIN, None, reason)
        return self._runtime.gate.release_sealed(subject, sealed, policy, run_id=self._run_id)

    async def _issue_missing_receipts(self, subject: Snapshot, policy: ReleasePolicy) -> None:
        covered = {
            r.verifier_identity for r in self._receipts if r.subject_digest == subject.digest
        }
        for dimension_id in sorted(policy.referenced_dimensions):
            for verifier in self._runtime.verifiers_for(dimension_id):
                identity = _identity_of(verifier)
                if identity not in covered:
                    self._remember_receipt(await self._issue_receipt(verifier, subject, ()))

    async def _issue_receipt(
        self, verifier: Verifier, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> Receipt:
        self._open_run()
        calls = _MediatedVerificationCalls(self)
        receipt = await self._runtime.issue_receipt(
            verifier, calls, subject, evidence, run_id=self._run_id
        )
        diagnostic_codes = ",".join(d.code for d in self._runtime.diagnostics_of(receipt))
        self._audit(
            AuditEventType.VERIFICATION_COMPLETED,
            operation_id=calls.operation_id,
            parent_operation_id=calls.parent_operation_id,
            target=verifier.dimension_id,
            decision=receipt.verdict.value,
            attributes={
                "verifier_id": verifier.verifier_id,
                "verifier_version": verifier.verifier_version,
                "receipt_id": receipt.tag,
                "diagnostic_codes": diagnostic_codes,
            },
        )
        return receipt

    @_active
    def read(self, label: SecurityLabel) -> None:
        self._runtime.require_labels()
        self._runtime.tracker.observe(self._run_id, label)

    @_active
    def label(self, value: Any, label: SecurityLabel) -> SignedLabel:
        return self._runtime.issue_label(self._run_id, snapshot_of(value), label)

    @_active
    def read_signed(self, value: Any, signed: SignedLabel) -> None:
        self._runtime.require_labels()
        label = self._runtime.labels.admit(signed, self._run_id, snapshot_of(value).digest)
        self._runtime.tracker.observe(self._run_id, label)

    @_active
    def declassify(self, declassifier_id: str, value: Any) -> Any:
        self._runtime.require_labels()
        input_label = self._runtime.tracker.current(self._run_id)
        declassifier = self._runtime.labels.declassifier_for(declassifier_id, input_label)
        if declassifier.transform is None:
            raise LabelError(f"sdk/runtime.py: declassifier: '{declassifier_id}' has no transform")
        output = declassifier.transform(value)
        self._runtime.issue_declassification(
            self._run_id, declassifier_id, input_label, snapshot_of(output)
        )
        return output


class _MediatedVerificationCalls:
    def __init__(self, context: Context) -> None:
        self._operation_id = _new_operation_id()
        self._parent_operation_id = context.scope_operation_id
        self._verification = context.scoped(self._operation_id)._outside_call_scopes()

    @property
    def operation_id(self) -> str:
        return self._operation_id

    @property
    def parent_operation_id(self) -> str | None:
        return self._parent_operation_id

    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        return await self._verification.invoke(OperationKind.MODEL_CALL, resource, action, value)

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        return await self._verification.invoke(OperationKind.INVOKE, resource, action, value)
