from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from tystio.agent._internal.runtime.runs.run_identity import RunSequence
from tystio.agent.kernel.clock import Clock
from tystio.agent.kernel.dimensions import AssuranceRegistry
from tystio.agent.kernel.effects.state import RecoveryMode
from tystio.agent.kernel.labels import Declassifier, Destination, SecurityLabel
from tystio.agent.kernel.operation import Adapter, Route, Rule
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.ports.audit import AsyncAuditSink, AuditSink, EventObserver, TraceLink
from tystio.agent.ports.journal import EffectJournal
from tystio.agent.ports.verification import DiagnosticRecords, Verifier
from tystio.agent.sdk.agents.policy_scope import PolicyScopeMode
from tystio.agent.sdk.audit.observation import ResultObserver
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.execution.development import FaultProfile, Fidelity
from tystio.agent.sdk.execution.limits import DEFAULT_LIMITS, RuntimeLimits
from tystio.agent.sdk.profile import Profile
from tystio.agent.sdk.security.config import SecurityConfig

if TYPE_CHECKING:
    from tystio.agent.sdk.agents.registered import Registered

MODULE = "sdk/execution/config.py"


def require_profile(profile: object) -> None:
    if profile is not None and not isinstance(profile, Profile):
        raise SdkError(f"{MODULE}: profile: must be a Profile, such as one a pack provides")


def _frozen[K, V](mapping: Mapping[K, V] | None) -> Mapping[K, V] | None:
    return None if mapping is None else MappingProxyType(dict(mapping))


@dataclass(frozen=True)
class RuntimeConfig:
    """Everything a runtime is built from, fixed before assembly reads any of it."""

    registry: AssuranceRegistry
    verifiers: Sequence[Verifier]
    policy_layers: Sequence[PolicyLayer] | None = None
    security: SecurityConfig | None = None
    adapters: Mapping[Route, Adapter] | None = None
    recovery: Mapping[Route, RecoveryMode] | None = None
    rules: Sequence[Rule] = ()
    fidelity: Fidelity = "fast"
    faults: FaultProfile | None = None
    clock: Clock | None = None
    audit_clock: Clock | None = None
    journal: EffectJournal | None = None
    destinations: Mapping[str, Destination] | None = None
    declassifiers: Mapping[str, Declassifier] | None = None
    source_labels: Mapping[Route, SecurityLabel] | None = None
    audit: AuditSink | AsyncAuditSink | None = None
    observers: Sequence[EventObserver] = ()
    result_observers: Sequence[ResultObserver] = ()
    trace_link: TraceLink | None = None
    agents: Sequence[Callable[..., Any]] = ()
    registered: Sequence["Registered[..., Any]"] = ()
    diagnostic_records: DiagnosticRecords | None = None
    limits: RuntimeLimits = field(default=DEFAULT_LIMITS)
    run_sequence: RunSequence | None = None
    policy_scope: PolicyScopeMode | None = None
    allow_agent_cycles: bool = False
    require_released_returns: bool | None = None
    profile: Profile | None = None
    providers: Sequence[Any] = ()

    def __post_init__(self) -> None:
        require_profile(self.profile)
        for name in (
            "verifiers",
            "rules",
            "observers",
            "result_observers",
            "agents",
            "registered",
            "providers",
        ):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if self.policy_layers is not None:
            object.__setattr__(self, "policy_layers", tuple(self.policy_layers))
        for name in ("adapters", "recovery", "destinations", "declassifiers", "source_labels"):
            object.__setattr__(self, name, _frozen(getattr(self, name)))


__all__ = ["RuntimeConfig", "require_profile"]
