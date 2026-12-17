from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from motif.agent.core.assurance.receipt import Verifier
from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.digest import UnverifiableValue, canonical_json, exact_json
from motif.agent.core.effects.errors import DefinitelyNotExecuted
from motif.agent.core.mediation.kernel import Adapter, Operation, OperationKind, Route
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.core.runs.clock import Clock
from motif.agent.sdk.agents.nodes import node_spec_of, route_text
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.adapters import MODEL_ACTION, JsonFunction, json_adapter
from motif.agent.sdk.security.config import SecurityConfig

MODULE = "sdk/execution/development.py"

Fidelity = Literal["fast", "remote"]

DEVELOPMENT_LAYER = "development"
DEVELOPMENT_OWNER = "development"


class RemoteContractViolation(SdkError): ...


class VirtualClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


@dataclass(frozen=True)
class FaultProfile:
    latency: timedelta = timedelta(0)
    reject_calls: frozenset[int] = frozenset()
    lose_response_calls: frozenset[int] = frozenset()


class FaultyTransport:
    def __init__(self, fidelity: Fidelity, faults: FaultProfile, clock: Clock) -> None:
        simulates_latency = fidelity == "remote" and faults.latency > timedelta(0)
        virtual_clock = clock if isinstance(clock, VirtualClock) else None
        if simulates_latency and virtual_clock is None:
            raise SdkError(
                f"{MODULE}: faults: latency is simulated by advancing a VirtualClock; "
                "the given clock cannot be advanced"
            )
        self._fidelity = fidelity
        self._faults = faults
        self._latency_clock = virtual_clock if simulates_latency else None
        self._calls = 0

    def wrap(self, adapter: Adapter) -> Adapter:
        async def call(content: bytes, operation: Operation) -> bytes:
            self._calls += 1
            index = self._calls
            if index in self._faults.reject_calls:
                raise DefinitelyNotExecuted(f"{MODULE}: transport: call {index} rejected")
            if self._latency_clock is not None:
                self._latency_clock.advance(self._faults.latency)
            result = await adapter(content, operation)
            if index in self._faults.lose_response_calls:
                raise TimeoutError(f"{MODULE}: transport: response of call {index} lost")
            if self._fidelity == "remote":
                self._require_serializable(result)
            return result

        return call

    def _require_serializable(self, result: bytes) -> None:
        try:
            exact_json(result)
        except (ValueError, UnverifiableValue) as error:
            raise RemoteContractViolation(
                f"{MODULE}: transport: result is not serializable JSON"
            ) from error


def declared_registry(
    agents: Sequence[Callable[..., Any]],
    verifiers: Sequence[Verifier],
    dimensions: Iterable[str] = (),
) -> AssuranceRegistry:
    declared: set[str] = {v.dimension_id for v in verifiers} | set(dimensions)
    for agent in agents:
        spec = node_spec_of(agent)
        if spec is not None:
            declared.update(spec.requires)
    registry = AssuranceRegistry()
    for dimension_id in sorted(declared):
        registry.register(dimension_id, owner=DEVELOPMENT_OWNER)
    return registry


@dataclass(frozen=True)
class DevelopmentRelease:
    """The security, release layer and registry a development runtime is built with."""

    security: SecurityConfig
    layer: PolicyLayer
    registry: AssuranceRegistry


def development_release(
    agents: Sequence[Callable[..., Any]],
    verifiers: Sequence[Verifier],
    *,
    require: frozenset[str],
    revisable: frozenset[str] = frozenset(),
    human_review: frozenset[str] = frozenset(),
    enforce: bool,
    registry: AssuranceRegistry | None = None,
    layer_name: str = DEVELOPMENT_LAYER,
) -> DevelopmentRelease:
    """Without ``enforce`` a verification shortfall is released and recorded as unenforced."""
    security = SecurityConfig.development()
    if not enforce:
        security = replace(security, allow_unenforced_release=True)
    layer = PolicyLayer(
        layer_name,
        required_dimensions=require,
        revisable_dimensions=revisable or None,
        human_review_dimensions=human_review,
    )
    declared = registry or declared_registry(agents, verifiers, require | revisable | human_review)
    return DevelopmentRelease(security, layer, declared)


def exact_json_function(function: JsonFunction) -> JsonFunction:

    async def checked(value: Any) -> Any:
        result = await function(value)
        try:
            canonical_json(result)
        except (TypeError, ValueError) as error:
            raise UnverifiableValue(
                f"{MODULE}: model: the function returned a value JSON "
                f"cannot hold exactly ({error}); return plain JSON values and amounts as "
                "strings"
            ) from error
        return result

    return checked


def development_adapters(
    models: Mapping[str, JsonFunction],
    providers: Sequence[Any],
    extra: Mapping[Route, Adapter] | None = None,
) -> dict[Route, Adapter]:
    adapters: dict[Route, Adapter] = {
        (OperationKind.MODEL_CALL, name, MODEL_ACTION): json_adapter(exact_json_function(function))
        for name, function in models.items()
    }
    for provider in providers:
        route = getattr(provider, "route", None)
        adapter = getattr(provider, "adapter", None)
        if route is None or adapter is None:
            raise SdkError(f"{MODULE}: providers: {provider!r} must have route and adapter")
        if route in adapters:
            raise SdkError(f"{MODULE}: providers: {route_text(route)} is registered twice")
        adapters[route] = adapter
    for route, adapter in (extra or {}).items():
        if route in adapters:
            raise SdkError(f"{MODULE}: adapters: {route_text(route)} is registered twice")
        adapters[route] = adapter
    return adapters


__all__ = [
    "DEVELOPMENT_LAYER",
    "DevelopmentRelease",
    "FaultProfile",
    "FaultyTransport",
    "Fidelity",
    "RemoteContractViolation",
    "VirtualClock",
    "declared_registry",
    "development_adapters",
    "development_release",
]
