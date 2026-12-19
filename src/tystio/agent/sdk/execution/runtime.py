from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from tystio.agent._internal.runtime.runs.run_identity import RunSequence
from tystio.agent.kernel.clock import Clock
from tystio.agent.kernel.dimensions import AssuranceRegistry
from tystio.agent.kernel.effects.outcome import Lookup
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.labels import Declassifier, Destination, SecurityLabel
from tystio.agent.kernel.operation import Adapter, Route, Rule
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.kernel.principal import PrincipalContext
from tystio.agent.kernel.receipts import Diagnostic
from tystio.agent.kernel.release import ReleasePolicy
from tystio.agent.ports.audit import AsyncAuditSink, AuditSink, EventObserver, TraceLink
from tystio.agent.ports.journal import EffectJournal
from tystio.agent.ports.verification import DiagnosticRecords, Verifier
from tystio.agent.sdk.agents.policy_scope import PolicyScopeMode
from tystio.agent.sdk.audit.observation import ResultObserver
from tystio.agent.sdk.errors import RuntimeClosed, SdkError
from tystio.agent.sdk.execution.adapters import JsonFunction
from tystio.agent.sdk.execution.analysis import AnalysisSnapshot, KnownDimensions
from tystio.agent.sdk.execution.assembly import assemble_runtime
from tystio.agent.sdk.execution.config import RuntimeConfig, require_profile
from tystio.agent.sdk.execution.context import Context
from tystio.agent.sdk.execution.development import (
    FaultProfile,
    Fidelity,
    development_adapters,
    development_release,
)
from tystio.agent.sdk.execution.health import RuntimeHealth, check_health
from tystio.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS, DEFAULT_LIMITS, RuntimeLimits
from tystio.agent.sdk.execution.resolution import (
    EffectResolution,
    reconcile_effect,
    resolve_effect,
)
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from tystio.agent.sdk.execution.services import RuntimeServices
from tystio.agent.sdk.execution.wiring import (
    RuntimeComponents,
    RuntimeParts,
    warn_unrequired_verifiers,
)
from tystio.agent.sdk.profile import Profile
from tystio.agent.sdk.security.config import (
    Protection,
    SecurityConfig,
    SecurityPosture,
    SecurityReport,
)
from tystio.agent.sdk.security.release_basis import ReleaseBasis
from tystio.agent.sdk.security.report import build_security_report

if TYPE_CHECKING:
    from tystio.agent.sdk.agents.registered import Registered

MODULE = "sdk/execution/runtime.py"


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

    def __init__(self, _parts: RuntimeParts, /) -> None:
        require_profile(_parts.profile)
        self._services = RuntimeServices(_parts)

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
        return cls(
            assemble_runtime(
                RuntimeConfig(
                    registry=registry,
                    verifiers=verifiers,
                    policy_layers=policy_layers,
                    security=security,
                    adapters=adapters,
                    recovery=recovery,
                    rules=rules,
                    fidelity=fidelity,
                    faults=faults,
                    clock=clock,
                    audit_clock=audit_clock,
                    journal=journal,
                    destinations=destinations,
                    declassifiers=declassifiers,
                    source_labels=source_labels,
                    audit=audit,
                    observers=observers,
                    result_observers=result_observers,
                    trace_link=trace_link,
                    agents=agents,
                    registered=registered,
                    diagnostic_records=diagnostic_records,
                    limits=limits,
                    run_sequence=run_sequence,
                    policy_scope=policy_scope,
                    allow_agent_cycles=allow_agent_cycles,
                    require_released_returns=require_released_returns,
                    profile=profile,
                    providers=providers,
                )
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
        warn_unrequired_verifiers(verifiers, agents, required)
        release = development_release(
            agents,
            verifiers,
            require=required,
            revisable=frozenset(revisable),
            enforce=enforce,
            registry=registry,
        )
        return cls.local(
            registry=release.registry,
            verifiers=verifiers,
            policy_layers=[release.layer],
            security=release.security,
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
        return self._services.recall_diagnostics(receipt_id)

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._services.release_policy

    def security_report(self) -> SecurityReport:
        services = self._services
        facts = replace(
            services.protection_facts(),
            released_returns_checked=services.require_released_returns,
        )
        return build_security_report(facts)

    @property
    def closed(self) -> bool:
        return self._services.closed

    @property
    def released(self) -> bool:
        return self._services.released

    async def aclose(self, *, drain_seconds: float | None = None) -> None:
        await self._services.aclose(drain_seconds=drain_seconds)

    async def health(self) -> RuntimeHealth:
        services = self._services
        return await check_health(
            services.effects, services.audit, closed=services.closed, open_runs=services.open_runs
        )

    async def recover_effects(self) -> Mapping[str, EffectState]:
        """Closes effects a stopped process left unfinished; a dispatched one becomes unknown."""
        if self._services.released:
            raise RuntimeClosed(
                f"{MODULE}: recover_effects: the runtime is closed; recover from a running one"
            )
        return MappingProxyType(await self._services.recovery.retry())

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
            closed=services.released,
        )

    async def reconcile_effect(
        self, effect_id: str, lookup: Lookup, *, operator: str
    ) -> EffectState:
        """Asks ``lookup`` whether an unknown status_lookup effect was applied and records it."""
        services = self._services
        return await reconcile_effect(
            services.effects,
            services.audit,
            effect_id,
            lookup,
            operator=operator,
            closed=services.released,
        )

    def suspended_runs(self) -> tuple[str, ...]:
        return self._services.suspended_runs()

    def abandon_suspended(self, external_id: str) -> bool:
        return self._services.abandon_suspended(external_id)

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
            journal=services.journal,
            release_basis=services.release_basis(),
            analysis=self._analysis_configuration(),
        )

    def replay_through(self, adapter: Adapter, adapter_id: str) -> None:
        """Serve every registered route from one recorded adapter, unless that bypasses checks."""
        services = self._services
        if services.closed:
            raise RuntimeClosed(f"{MODULE}: replay: the runtime is closed")
        if services.open_runs:
            raise SdkError(
                f"{MODULE}: replay: refused; {services.open_runs} run(s) are open and would mix "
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

    def _analysis_configuration(self) -> AnalysisSnapshot:
        services = self._services
        return AnalysisSnapshot(
            verifier_dimensions=services.verifier_dimensions(),
            required_dimensions=self.release_policy.required_dimensions,
            registered_routes=services.kernel.registered_routes(),
            registry=KnownDimensions(services.known_dimensions()),
        )


def services_of(runtime: Runtime) -> RuntimeServices:
    return runtime._services


__all__ = ["Runtime", "RuntimeInventory", "services_of"]
