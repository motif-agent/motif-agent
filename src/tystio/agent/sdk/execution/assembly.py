from collections.abc import Iterable

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.release import ReleaseGate
from tystio.agent._internal.runtime.runs.run_identity import OpenRuns
from tystio.agent.platform.clock import wall_clock
from tystio.agent.sdk.audit.emitter import AuditEmitter
from tystio.agent.sdk.execution.config import RuntimeConfig
from tystio.agent.sdk.execution.development import (
    FaultProfile,
    FaultyTransport,
    development_adapters,
)
from tystio.agent.sdk.execution.providers import ProviderClients
from tystio.agent.sdk.execution.wiring import (
    RuntimeComponents,
    RuntimeParts,
    assemble_mediation,
    receipt_services,
    resolve_local_settings,
)
from tystio.agent.sdk.profile import Profile, Profiled
from tystio.agent.sdk.security.assembly import SecurityAssembly
from tystio.agent.sdk.security.config import SecurityPosture


def profiled_verifiers[V](verifiers: Iterable[V], profile: Profile | None) -> tuple[V, ...]:
    if profile is None:
        return tuple(verifiers)
    return tuple(
        verifier.with_profile(profile) if isinstance(verifier, Profiled) else verifier
        for verifier in verifiers
    )


def assemble_runtime(config: RuntimeConfig) -> RuntimeParts:
    """The one place that builds and wires a runtime's engines from a fixed configuration."""
    adapters = development_adapters({}, config.providers, config.adapters or {})
    settings = resolve_local_settings(
        registry=config.registry,
        verifiers=profiled_verifiers(config.verifiers, config.profile),
        security=config.security,
        policy_layers=config.policy_layers,
        policy_scope=config.policy_scope,
        clock=config.clock,
        adapters=adapters,
        recovery=config.recovery,
        agents=config.agents,
        registered=config.registered,
    )
    security, clock = settings.config, settings.clock
    open_runs = OpenRuns()
    emitter = AuditEmitter(
        sink=config.audit,
        clock=config.audit_clock or wall_clock,
        fail_closed=security.posture is SecurityPosture.SECURE,
        policy_version=settings.policy_version,
        observers=config.observers,
        trace_link=config.trace_link,
        principal_key=security.audit_principal_key,
    )
    assembly = SecurityAssembly(
        security,
        registry=config.registry,
        policy_layers=settings.layers,
        journal=config.journal,
        adapters=settings.adapters,
        has_verifiers=bool(settings.verifiers),
        destinations=config.destinations,
        declassifiers=config.declassifiers,
        source_labels=config.source_labels,
        audit=emitter,
    )
    authority, issuer = receipt_services(
        assembly,
        settings.verifiers,
        clock=clock,
        policy_version=settings.policy_version,
        diagnostic_records=config.diagnostic_records,
        open_runs=open_runs,
        max_evidence_records=config.limits.max_evidence_records,
    )
    if security.policy_holder is not None:
        security.policy_holder.attach(authority)
        security.policy_holder.attach(issuer)
    mediation = assemble_mediation(
        settings,
        assembly,
        emitter,
        open_runs,
        rules=config.rules,
        destinations=config.destinations,
        declassifiers=config.declassifiers,
        source_labels=config.source_labels,
        transport=FaultyTransport(config.fidelity, config.faults or FaultProfile(), clock),
        limits=config.limits,
        profile=config.profile,
    )
    kernel = mediation.kernel
    assembly.bind(kernel)
    return RuntimeParts(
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
        registry=config.registry,
        components=RuntimeComponents(
            dict(settings.adapters),
            settings.verifiers,
            tuple(settings.layers or ()),
            tuple(config.agents),
            tuple(config.registered),
        ),
        source_labels=config.source_labels or {},
        result_observers=tuple(config.result_observers),
        limits=config.limits,
        run_sequence=config.run_sequence,
        allow_agent_cycles=config.allow_agent_cycles,
        require_released_returns=(
            security.posture is SecurityPosture.SECURE
            if config.require_released_returns is None
            else config.require_released_returns
        ),
        profile=config.profile,
        providers=ProviderClients(config.providers),
    )


__all__ = ["assemble_runtime", "profiled_verifiers"]
