import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    DiagnosticRecords,
    Receipt,
    SealedReceiptSet,
    VerificationCalls,
    Verifier,
)
from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.assurance.release import ReleaseGate, ReleasePolicy
from motif.agent.core.audit import AsyncAuditSink, AuditSink, EventObserver, TraceLink
from motif.agent.core.checks import require_flag
from motif.agent.core.digest import Snapshot
from motif.agent.core.effects.access import discard_settled_calls_off_loop
from motif.agent.core.effects.journal import (
    EffectJournal,
    discard_settled_calls,
    is_process_local,
    is_volatile,
)
from motif.agent.core.effects.managed import ManagedEffect
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import Adapter, Operation, Route, Rule
from motif.agent.core.mediation.labels import (
    DeclassificationGrant,
    Declassifier,
    Destination,
    LabelError,
    SecurityLabel,
    SignedLabel,
)
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import Clock, wall_clock
from motif.agent.core.runs.run_identity import OpenRuns, RunIdentity, RunSequence
from motif.agent.sdk.agents.policy_scope import PolicyScopeMode
from motif.agent.sdk.agents.tool_keys import require_tool_keys
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.audit.observation import ResultObserver
from motif.agent.sdk.errors import RuntimeClosed, SdkError
from motif.agent.sdk.execution.adapters import JsonFunction
from motif.agent.sdk.execution.analysis import AnalysisSnapshot, KnownDimensions
from motif.agent.sdk.execution.context import ENTRY_ATTRIBUTE, Context
from motif.agent.sdk.execution.development import (
    DEVELOPMENT_LAYER,
    FaultProfile,
    FaultyTransport,
    Fidelity,
    declared_registry,
    development_adapters,
)
from motif.agent.sdk.execution.health import RuntimeHealth, check_health
from motif.agent.sdk.execution.lifecycle import enter_run, leave_run
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS, DEFAULT_LIMITS, RuntimeLimits
from motif.agent.sdk.execution.parallel import SharedSlots
from motif.agent.sdk.execution.providers import ProviderClients
from motif.agent.sdk.execution.resolution import EffectResolution, resolve_effect
from motif.agent.sdk.execution.runs import (
    DEFAULT_PRINCIPAL,
    RunAdmission,
    current_task,
    require_drain_seconds,
    require_journal_in_this_process,
    require_own_run_id,
    require_principal,
)
from motif.agent.sdk.execution.wiring import (
    RuntimeComponents,
    RuntimeParts,
    assemble_mediation,
    receipt_services,
    resolve_local_settings,
    warn_unrequired_verifiers,
)
from motif.agent.sdk.failures import failure_reason
from motif.agent.sdk.profile import Profile, _configured
from motif.agent.sdk.release.verification import RELEASE_TARGET
from motif.agent.sdk.security.assembly import SecurityAssembly
from motif.agent.sdk.security.config import (
    Protection,
    SecurityConfig,
    SecurityConfigurationError,
    SecurityPosture,
    SecurityReport,
)
from motif.agent.sdk.security.release_basis import ReleaseBasis, unavailable_release_policy
from motif.agent.sdk.security.report import build_security_report

if TYPE_CHECKING:
    from motif.agent.sdk.agents.registered import Registered

MODULE = "sdk/execution/runtime.py"

PROFILE_ATTRIBUTE = "profile"


def _require_profile(profile: object) -> None:
    if profile is not None and not isinstance(profile, Profile):
        raise SdkError(f"{MODULE}: profile: must be a Profile, such as one a pack provides")


@dataclass(frozen=True)
class RuntimeInventory:
    """What a runtime was built with, read together for manifests, checks and the CLI."""

    components: RuntimeComponents
    routes: frozenset[Route]
    journal: EffectJournal
    release_basis: ReleaseBasis
    analysis: AnalysisSnapshot


class Runtime:
    """Made by Runtime.local, Runtime.development or App; the constructor is internal."""

    _closed = False
    _released = False
    _draining: "asyncio.Future[None] | None" = None
    _releasing: "asyncio.Future[None] | None" = None
    _journal_closed = False
    _journal_recovered = False

    def __init__(self, _parts: RuntimeParts, /) -> None:
        parts = _parts
        settings, assembly, limits = parts.settings, parts.assembly, parts.limits
        _require_profile(parts.profile)
        self._profile = parts.profile
        self._require_released_returns = require_flag(
            MODULE, "require_released_returns", parts.require_released_returns
        )
        self._allow_agent_cycles = require_flag(
            MODULE, "allow_agent_cycles", parts.allow_agent_cycles
        )
        self._max_agent_depth = limits.max_agent_depth
        self._max_release_records = limits.max_release_records
        self._max_parallel_verifications = limits.max_parallel_verifications
        self._verification_slots = SharedSlots(limits.max_verifications_in_flight)
        self._policy_scope = settings.policy_scope
        self._runs = RunAdmission(parts.open_runs, limits, sequence=parts.run_sequence)
        if parts.result_observers and assembly.posture is SecurityPosture.SECURE:
            raise SecurityConfigurationError(
                f"{MODULE}: result_observers: block results and release candidates "
                "leave the mediation boundary, so they are refused in the SECURE posture"
            )
        self._result_observers = parts.result_observers
        self._audit = parts.emitter
        self._security = assembly
        self._receipt_issuer = parts.issuer
        self._tracker = parts.mediation.tracker
        self._label_issuer = parts.mediation.label_issuer
        self._source_labels = dict(parts.source_labels)
        self._disclosure = parts.mediation.disclosure
        self._agent_scope = settings.agent_scope
        self._authority = parts.authority
        self._registry = parts.registry
        self._components = parts.components
        self._gate = parts.gate
        self._verifiers: dict[str, tuple[Verifier, ...]] = dict(settings.grouped)
        self._effects = parts.effects
        self._kernel = parts.mediation.kernel
        self._labels = parts.mediation.labels
        self._clock = settings.clock
        self._providers = parts.providers
        self._runs.add_closer(self._providers.close_run)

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
        registered: Sequence["Registered[..., Any]"] = (),
        diagnostic_records: DiagnosticRecords | None = None,
        limits: RuntimeLimits = DEFAULT_LIMITS,
        run_sequence: RunSequence | None = None,
        policy_scope: PolicyScopeMode | None = None,
        allow_agent_cycles: bool = False,
        require_released_returns: bool | None = None,
        profile: Profile | None = None,
        providers: Sequence[Any] = (),
    ) -> Self:
        _require_profile(profile)
        adapters = development_adapters({}, providers, adapters or {})
        settings = resolve_local_settings(
            registry=registry,
            verifiers=_configured(verifiers, profile),
            security=security,
            policy_layers=policy_layers,
            policy_scope=policy_scope,
            clock=clock,
            adapters=adapters,
            recovery=recovery,
            agents=agents,
            registered=registered,
        )
        config, clock = settings.config, settings.clock
        open_runs = OpenRuns()
        emitter = AuditEmitter(
            sink=audit,
            clock=audit_clock or wall_clock,
            fail_closed=config.posture is SecurityPosture.SECURE,
            policy_version=settings.policy_version,
            observers=observers,
            trace_link=trace_link,
            principal_key=config.audit_principal_key,
        )
        assembly = SecurityAssembly(
            config,
            registry=registry,
            policy_layers=settings.layers,
            journal=journal,
            adapters=settings.adapters,
            has_verifiers=bool(settings.verifiers),
            destinations=destinations,
            declassifiers=declassifiers,
            source_labels=source_labels,
            audit=emitter,
        )
        authority, issuer = receipt_services(
            assembly,
            settings.verifiers,
            clock=clock,
            policy_version=settings.policy_version,
            diagnostic_records=diagnostic_records,
            open_runs=open_runs,
            max_evidence_records=limits.max_evidence_records,
        )
        if config.policy_holder is not None:
            config.policy_holder.attach(authority)
            config.policy_holder.attach(issuer)
        mediation = assemble_mediation(
            settings,
            assembly,
            emitter,
            open_runs,
            rules=rules,
            destinations=destinations,
            declassifiers=declassifiers,
            source_labels=source_labels,
            transport=FaultyTransport(fidelity, faults or FaultProfile(), clock),
            limits=limits,
            profile=profile,
        )
        kernel = mediation.kernel
        assembly.bind(kernel)
        if assembly.journal_in_use and not assembly.volatile_journal:
            require_tool_keys(MODULE, registered)
        return cls(
            RuntimeParts(
                settings=settings,
                assembly=assembly,
                emitter=emitter,
                authority=authority,
                issuer=issuer,
                mediation=mediation,
                effects=ManagedEffect(
                    kernel,
                    assembly.journal,
                    settings.recovery,
                    on_transition=emitter.transition_hook,
                ),
                gate=ReleaseGate(
                    authority,
                    require_sealed=assembly.require_sealed,
                    diagnostics=issuer.diagnostics,
                ),
                open_runs=open_runs,
                registry=registry,
                components=RuntimeComponents(
                    dict(settings.adapters),
                    settings.verifiers,
                    tuple(settings.layers or ()),
                    tuple(agents),
                    tuple(registered),
                ),
                source_labels=source_labels or {},
                result_observers=tuple(result_observers),
                limits=limits,
                run_sequence=run_sequence,
                allow_agent_cycles=allow_agent_cycles,
                require_released_returns=(
                    config.posture is SecurityPosture.SECURE
                    if require_released_returns is None
                    else require_released_returns
                ),
                profile=profile,
                providers=ProviderClients(providers),
            )
        )

    @classmethod
    def development(
        cls,
        *,
        models: Mapping[str, JsonFunction] | None = None,
        providers: Sequence[Any] = (),
        agents: Sequence[Callable[..., Any]] = (),
        registered: Sequence["Registered[..., Any]"] = (),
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
        require_released_returns: bool | None = None,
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
        return cls.local(
            registry=registry
            or declared_registry(agents, verifiers, required | revisable_dimensions),
            verifiers=verifiers,
            policy_layers=[layer],
            security=security,
            adapters=development_adapters(models or {}, (), adapters or {}),
            providers=providers,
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

    @property
    def posture(self) -> SecurityPosture:
        return self._security.posture

    @property
    def policy_version(self) -> str:
        label = self._security.policy_label()
        return self._audit.policy_version if label is None else label

    def _diagnostics_of(self, receipt: Receipt) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.diagnostics.get(receipt, ())

    def recall_diagnostics(self, receipt_id: str) -> tuple[Diagnostic, ...]:
        """The diagnostics of a receipt by its id, from memory or the diagnostic_records store."""
        return self._receipt_issuer.recall_diagnostics(receipt_id)

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._security.release_basis().policy or unavailable_release_policy()

    def _release_basis(self) -> ReleaseBasis:
        return self._security.release_basis()

    def _release_state(self, *, agent_node_id: str | None = None) -> tuple[str, ReleaseBasis]:
        version, basis = self._security.release_state()
        if self._agent_scope is not None and agent_node_id is not None:
            basis = self._agent_scope.basis_for(agent_node_id)
        return self.policy_version if version is None else version, basis

    def _permission_denial(self, operation: Operation) -> str | None:
        return self._security.permission_denial(operation)

    def security_report(self) -> SecurityReport:
        facts = replace(
            self._security.protection_facts(),
            released_returns_checked=self._require_released_returns,
        )
        return build_security_report(facts)

    async def _issue_receipt(
        self,
        verifier: Verifier,
        calls: VerificationCalls,
        subject: Snapshot,
        evidence: Sequence[Snapshot] = (),
        *,
        run_id: str | None = None,
    ) -> Receipt:
        self._require_receipts()
        return await self._receipt_issuer.issue(verifier, calls, subject, evidence, run_id=run_id)

    def _seal_receipts(
        self, run_id: str, subject_digest: str, receipts: Sequence[Receipt]
    ) -> SealedReceiptSet:
        self._require_receipts()
        return self._receipt_issuer.seal(run_id, subject_digest, receipts)

    def _supersede_receipt(self, run_id: str, held: Receipt, newer: Receipt) -> None:
        self._require_receipts()
        self._receipt_issuer.supersede(run_id, held, newer)

    @property
    def _receipts_in_use(self) -> bool:
        return self._security.receipts_in_use

    @property
    def _release_enforced(self) -> bool:
        return self._security.release_enforced

    def _require_receipts(self) -> None:
        if not self._receipts_in_use:
            raise SdkError(
                f"{MODULE}: receipts: not in use; register a verifier and configure receipt "
                "keys to issue receipts"
            )

    def _observe_replayed_source(self, route: Route, run_id: str) -> None:
        label = self._source_labels.get(route)
        if label is not None:
            self._tracker.observe(run_id, label)

    def _release_disclosure_denial(self, run_id: str, payload_digest: str) -> str | None:
        if self._disclosure is None:
            return None
        return self._disclosure.release_denial(run_id, payload_digest, RELEASE_TARGET)

    @property
    def _labels_in_use(self) -> bool:
        return self._security.labels_in_use

    def _require_labels(self) -> None:
        if not self._labels_in_use:
            raise LabelError(
                f"{MODULE}: labels: not in use; declare destinations, declassifiers or "
                "source_labels to enable labels"
            )

    def _issue_label(self, run_id: str, value: Snapshot, label: SecurityLabel) -> SignedLabel:
        self._require_labels()
        return self._label_issuer.label(run_id, value, label)

    def _issue_declassification(
        self, run_id: str, declassifier_id: str, input_label: SecurityLabel, output: Snapshot
    ) -> DeclassificationGrant:
        self._require_labels()
        return self._label_issuer.declassify(run_id, declassifier_id, input_label, output)

    def _verifiers_for(self, dimension_id: str) -> tuple[Verifier, ...]:
        return self._verifiers.get(dimension_id, ())

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def released(self) -> bool:
        return self._released

    async def aclose(self, *, drain_seconds: float | None = None) -> None:
        if drain_seconds is not None:
            require_drain_seconds(drain_seconds)
        self._closed = True
        if drain_seconds is not None and self._draining is None:
            self._draining = asyncio.ensure_future(self._runs.drain(drain_seconds, current_task()))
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
            await self._audit.aclose()
        finally:
            try:
                await self._close_journal()
            finally:
                await self._providers.aclose()
        self._released = True

    async def _close_journal(self) -> None:
        closing = getattr(self._security.journal, "close", None)
        if self._journal_closed or not callable(closing):
            return
        await self._effects.read_journal(lambda journal: closing())
        self._journal_closed = True

    def _release_ended(self, releasing: "asyncio.Future[None]") -> None:
        if releasing.cancelled() or releasing.exception() is not None:
            self._releasing = None

    def _drain_ended(self, draining: "asyncio.Future[None]") -> None:
        if draining.cancelled() or draining.exception() is not None:
            self._draining = None

    async def health(self) -> RuntimeHealth:
        return await check_health(
            self._effects, self._audit, closed=self._closed, open_runs=self._runs.count
        )

    async def recover_effects(self) -> Mapping[str, EffectState]:
        """Closes effects a stopped process left unfinished; a dispatched one becomes unknown."""
        if self._released:
            raise RuntimeClosed(
                f"{MODULE}: recover_effects: the runtime is closed; recover from a running one"
            )
        return MappingProxyType(await self._effects.arecover())

    async def _recover_before_first_run(self) -> None:
        # Why: a durable process-local journal is a file locked to one process, so an unfinished
        # effect it holds before the first run was left by a process that stopped. A memory journal
        # cannot outlive its process, and a shared one may still be dispatching the effect
        # elsewhere, so those are recovered only when an operator calls recover_effects.
        journal = self._security.journal
        if self._journal_recovered or is_volatile(journal) or not is_process_local(journal):
            return
        self._journal_recovered = True
        recovered = await self._effects.arecover()
        if recovered:
            logging.getLogger(__name__).warning(
                f"{MODULE}: recover: a stopped process left {len(recovered)} effects unfinished; "
                f"they are now {sorted({state.value for state in recovered.values()})}; "
                "settle unknown ones with runtime.resolve_effect"
            )

    async def resolve_effect(
        self, effect_id: str, outcome: EffectResolution, *, operator: str
    ) -> EffectState:
        return await resolve_effect(
            self._effects, self._audit, effect_id, outcome, operator=operator, closed=self._released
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
        require_principal(self.posture, principal)
        require_journal_in_this_process(self._security)
        require_own_run_id(external_id, delegated=delegated)
        return self._runs.admit(
            external_id,
            started_at=started_at or self._clock(),
            resumes_suspended=resumes_suspended,
        )

    def _unclaim_run(self, identity: RunIdentity) -> None:
        self._runs.release(identity)
        discard_settled_calls(self._security.journal, identity.key)

    async def _release_run(self, identity: RunIdentity) -> None:
        """Like _unclaim_run, with a blocking journal's cleanup kept off the event loop."""
        self._runs.release(identity)
        await discard_settled_calls_off_loop(self._security.journal, identity.key)

    def _end_run(self, key: str, *, recorded: bool) -> None:
        """Retire the open run ``key``, or keep it suspended when its end went unrecorded."""
        self._runs.end(key, recorded=recorded)

    def _run_is_open(self, key: str) -> bool:
        return self._runs.is_open(key)

    @property
    def _effect_journal_volatile(self) -> bool:
        return self._security.volatile_journal

    @property
    def _effect_keys_required(self) -> bool:
        """Whether an unkeyed tool is refused: the journal is in use and outlives the process."""
        security = self._security
        return security.journal_in_use and not security.volatile_journal

    def suspended_runs(self) -> tuple[str, ...]:
        return self._runs.suspended_runs()

    def abandon_suspended(self, external_id: str) -> bool:
        return self._runs.abandon_suspended(external_id)

    @asynccontextmanager
    async def run(
        self,
        external_id: str,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        *,
        closing_seconds: float = DEFAULT_CLOSING_SECONDS,
    ) -> AsyncIterator[Context]:
        async with self._run_scope(external_id, principal, closing_seconds) as context:
            yield context

    @asynccontextmanager
    async def _run_scope(
        self,
        external_id: str,
        principal: PrincipalContext,
        closing_seconds: float,
        *,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
        delegated: bool = False,
    ) -> AsyncIterator[Context]:
        identity = self._claim_run(external_id, principal=principal, delegated=delegated)
        async with self._claimed_run(
            identity,
            partial(Context, self, principal=principal),
            closing_seconds,
            entry=entry,
            attributes=attributes,
        ) as context:
            yield context

    @asynccontextmanager
    async def _claimed_run[C: Context](
        self,
        identity: RunIdentity,
        context_for: Callable[[RunIdentity], C],
        closing_seconds: float,
        *,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
    ) -> AsyncIterator[C]:
        """The one way a run opens and closes; the run is released however it ends."""
        try:
            await self._recover_before_first_run()
            context = context_for(identity)
            run = context._run
            run.entry = entry
            await context._open_run(self._opened_attributes(entry, attributes))
            failure: str | None = None
            in_flight: BaseException | None = None
            try:
                previous = enter_run(run.lifecycle)
                try:
                    yield context
                finally:
                    leave_run(run.lifecycle, previous)
            except BaseException as error:
                failure, in_flight = failure_reason(error), error
                raise
            finally:
                await context._finish(failure, closing_seconds, in_flight)
        finally:
            try:
                await self._runs.close_resources(identity.external.external_id)
            finally:
                await self._release_run(identity)

    def _opened_attributes(
        self, entry: str | None, attributes: Mapping[str, str] | None
    ) -> dict[str, str] | None:
        opened = {
            **({} if entry is None else {ENTRY_ATTRIBUTE: entry}),
            **({} if self._profile is None else {PROFILE_ATTRIBUTE: self._profile.name}),
            **(attributes or {}),
        }
        return opened or None

    def inventory(self) -> RuntimeInventory:
        return RuntimeInventory(
            components=self._components,
            routes=self._kernel.registered_routes(),
            journal=self._effects.journal,
            release_basis=self._release_basis(),
            analysis=self._analysis_configuration(),
        )

    def replay_through(self, adapter: Adapter, adapter_id: str) -> None:
        """Serve every registered route from one recorded adapter, unless that bypasses checks."""
        if self._closed:
            raise RuntimeClosed(f"{MODULE}: replay: the runtime is closed")
        if self._runs.count:
            raise SdkError(
                f"{MODULE}: replay: refused; {self._runs.count} run(s) are open and would mix "
                "live and recorded calls; replay before the first run"
            )
        if self._labels_in_use:
            protection = "information labels"
        elif Protection.APPROVAL in self.security_report().active:
            protection = "approval"
        else:
            for route in self._kernel.registered_routes():
                self._kernel.replace_adapter(route, adapter, adapter_id)
            return
        raise SdkError(
            f"{MODULE}: replay: refused; the runtime enforces {protection} on adapter routes, "
            "which a replay would bypass"
        )

    def _analysis_configuration(self) -> AnalysisSnapshot:
        return AnalysisSnapshot(
            verifier_dimensions=frozenset(self._verifiers),
            required_dimensions=self.release_policy.required_dimensions,
            registered_routes=self._kernel.registered_routes(),
            registry=KnownDimensions(self._registry.known_dimensions()),
        )


__all__ = ["Runtime", "RuntimeInventory"]
