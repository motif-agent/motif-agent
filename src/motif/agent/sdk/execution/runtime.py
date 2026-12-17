import asyncio
from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    DiagnosticRecords,
    Verifier,
)
from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.assurance.release import ReleaseGate, ReleasePolicy
from motif.agent.core.audit import AsyncAuditSink, AuditSink, EventObserver, TraceLink
from motif.agent.core.effects.journal import (
    EffectJournal,
)
from motif.agent.core.effects.managed import ManagedEffect
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import Adapter, Route, Rule
from motif.agent.core.mediation.labels import (
    Declassifier,
    Destination,
    SecurityLabel,
)
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import Clock, wall_clock
from motif.agent.core.runs.run_identity import OpenRuns, RunSequence
from motif.agent.sdk.agents.policy_scope import PolicyScopeMode
from motif.agent.sdk.agents.tool_keys import require_tool_keys
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.audit.observation import ResultObserver
from motif.agent.sdk.errors import RuntimeClosed, SdkError
from motif.agent.sdk.execution.adapters import JsonFunction
from motif.agent.sdk.execution.analysis import AnalysisSnapshot, KnownDimensions
from motif.agent.sdk.execution.context import Context
from motif.agent.sdk.execution.development import (
    DEVELOPMENT_LAYER,
    FaultProfile,
    FaultyTransport,
    Fidelity,
    declared_registry,
    development_adapters,
)
from motif.agent.sdk.execution.health import RuntimeHealth, check_health
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS, DEFAULT_LIMITS, RuntimeLimits
from motif.agent.sdk.execution.providers import ProviderClients
from motif.agent.sdk.execution.resolution import EffectResolution, resolve_effect
from motif.agent.sdk.execution.runs import (
    DEFAULT_PRINCIPAL,
    current_task,
    require_drain_seconds,
)
from motif.agent.sdk.execution.services import RuntimeServices
from motif.agent.sdk.execution.wiring import (
    RuntimeComponents,
    RuntimeParts,
    assemble_mediation,
    receipt_services,
    resolve_local_settings,
    warn_unrequired_verifiers,
)
from motif.agent.sdk.profile import Profile, _configured
from motif.agent.sdk.security.assembly import SecurityAssembly
from motif.agent.sdk.security.config import (
    Protection,
    SecurityConfig,
    SecurityPosture,
    SecurityReport,
)
from motif.agent.sdk.security.release_basis import ReleaseBasis
from motif.agent.sdk.security.report import build_security_report

if TYPE_CHECKING:
    from motif.agent.sdk.agents.registered import Registered

MODULE = "sdk/execution/runtime.py"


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

    _released = False
    _draining: "asyncio.Future[None] | None" = None
    _releasing: "asyncio.Future[None] | None" = None
    _journal_closed = False
    _journal_recovered = False

    def __init__(self, _parts: RuntimeParts, /) -> None:
        _require_profile(_parts.profile)
        self._services = RuntimeServices(self, _parts)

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
        return self._services.posture

    @property
    def policy_version(self) -> str:
        return self._services.policy_version

    def recall_diagnostics(self, receipt_id: str) -> tuple[Diagnostic, ...]:
        """The diagnostics of a receipt by its id, from memory or the diagnostic_records store."""
        return self._services.receipt_issuer.recall_diagnostics(receipt_id)

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._services.release_policy

    def security_report(self) -> SecurityReport:
        services = self._services
        facts = replace(
            services.security.protection_facts(),
            released_returns_checked=services.require_released_returns,
        )
        return build_security_report(facts)

    @property
    def closed(self) -> bool:
        return self._services.closed

    @property
    def released(self) -> bool:
        return self._released

    async def aclose(self, *, drain_seconds: float | None = None) -> None:
        if drain_seconds is not None:
            require_drain_seconds(drain_seconds)
        runs = self._services.runs
        self._services.closed = True
        if drain_seconds is not None and self._draining is None:
            self._draining = asyncio.ensure_future(runs.drain(drain_seconds, current_task()))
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
        services = self._services
        try:
            await services.audit.aclose()
        finally:
            try:
                await self._close_journal()
            finally:
                await services.providers.aclose()
        self._released = True

    async def _close_journal(self) -> None:
        services = self._services
        closing = getattr(services.security.journal, "close", None)
        if self._journal_closed or not callable(closing):
            return
        await services.effects.read_journal(lambda journal: closing())
        self._journal_closed = True

    def _release_ended(self, releasing: "asyncio.Future[None]") -> None:
        if releasing.cancelled() or releasing.exception() is not None:
            self._releasing = None

    def _drain_ended(self, draining: "asyncio.Future[None]") -> None:
        if draining.cancelled() or draining.exception() is not None:
            self._draining = None

    async def health(self) -> RuntimeHealth:
        services = self._services
        return await check_health(
            services.effects, services.audit, closed=services.closed, open_runs=services.runs.count
        )

    async def recover_effects(self) -> Mapping[str, EffectState]:
        """Closes effects a stopped process left unfinished; a dispatched one becomes unknown."""
        if self._released:
            raise RuntimeClosed(
                f"{MODULE}: recover_effects: the runtime is closed; recover from a running one"
            )
        return MappingProxyType(await self._services.effects.arecover())

    async def resolve_effect(
        self, effect_id: str, outcome: EffectResolution, *, operator: str
    ) -> EffectState:
        services = self._services
        return await resolve_effect(
            services.effects,
            services.audit,
            effect_id,
            outcome,
            operator=operator,
            closed=self._released,
        )

    def suspended_runs(self) -> tuple[str, ...]:
        return self._services.runs.suspended_runs()

    def abandon_suspended(self, external_id: str) -> bool:
        return self._services.runs.abandon_suspended(external_id)

    @asynccontextmanager
    async def run(
        self,
        external_id: str,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        *,
        closing_seconds: float = DEFAULT_CLOSING_SECONDS,
    ) -> AsyncIterator[Context]:
        async with self._services.run_scope(external_id, principal, closing_seconds) as context:
            yield context

    def inventory(self) -> RuntimeInventory:
        services = self._services
        return RuntimeInventory(
            components=services.components,
            routes=services.kernel.registered_routes(),
            journal=services.effects.journal,
            release_basis=self._release_basis(),
            analysis=self._analysis_configuration(),
        )

    def replay_through(self, adapter: Adapter, adapter_id: str) -> None:
        """Serve every registered route from one recorded adapter, unless that bypasses checks."""
        services = self._services
        if services.closed:
            raise RuntimeClosed(f"{MODULE}: replay: the runtime is closed")
        if services.runs.count:
            raise SdkError(
                f"{MODULE}: replay: refused; {services.runs.count} run(s) are open and would mix "
                "live and recorded calls; replay before the first run"
            )
        if services.labels_in_use:
            protection = "information labels"
        elif Protection.APPROVAL in self.security_report().active:
            protection = "approval"
        else:
            for route in services.kernel.registered_routes():
                services.kernel.replace_adapter(route, adapter, adapter_id)
            return
        raise SdkError(
            f"{MODULE}: replay: refused; the runtime enforces {protection} on adapter routes, "
            "which a replay would bypass"
        )

    def _release_basis(self) -> ReleaseBasis:
        return self._services.security.release_basis()

    def _analysis_configuration(self) -> AnalysisSnapshot:
        services = self._services
        return AnalysisSnapshot(
            verifier_dimensions=frozenset(services.verifiers),
            required_dimensions=self.release_policy.required_dimensions,
            registered_routes=services.kernel.registered_routes(),
            registry=KnownDimensions(services.registry.known_dimensions()),
        )


def services_of(runtime: Runtime) -> RuntimeServices:
    return runtime._services


__all__ = ["Runtime", "RuntimeInventory", "services_of"]
