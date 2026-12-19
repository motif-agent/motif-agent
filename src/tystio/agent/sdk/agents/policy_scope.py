import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from tystio.agent.kernel.dimensions import AssuranceRegistry
from tystio.agent.kernel.policy.layers import PolicyLayer, combine
from tystio.agent.sdk.agents.nodes import NodeKind, node_spec_of
from tystio.agent.sdk.errors import SdkError, SdkWarning
from tystio.agent.sdk.security.release_basis import ReleaseBasis

MODULE = "sdk/agents/policy_scope.py"

PolicyScopeMode = Literal["union", "agent"]
POLICY_SCOPE_MODES: tuple[str, ...] = ("union", "agent")
AGENT_LAYER_PREFIX = "agent:"


def require_policy_scope_mode(mode: str) -> None:
    if mode not in POLICY_SCOPE_MODES:
        raise SdkError(
            f"{MODULE}: policy_scope: '{mode}' must be one of {list(POLICY_SCOPE_MODES)}"
        )


def agent_layers_of(agents: Sequence[Callable[..., Any]]) -> dict[str, PolicyLayer]:
    layers: dict[str, PolicyLayer] = {}
    for agent in agents:
        spec = node_spec_of(agent)
        if spec is None or spec.kind is not NodeKind.AGENT:
            raise SdkError(f"{MODULE}: agents: {agent!r} is not decorated with @agent")
        layers[spec.node_id] = PolicyLayer(
            f"{AGENT_LAYER_PREFIX}{spec.node_id}", required_dimensions=frozenset(spec.requires)
        )
    return layers


@dataclass(frozen=True)
class AgentPolicyScope:
    union: ReleaseBasis
    base: ReleaseBasis
    by_agent: Mapping[str, ReleaseBasis]

    def basis_for(self, agent_node_id: str | None) -> ReleaseBasis:
        if agent_node_id is None:
            return self.union
        return self.by_agent.get(agent_node_id, self.base)


def _basis_of(layers: Sequence[PolicyLayer], registry: AssuranceRegistry) -> ReleaseBasis:
    return ReleaseBasis(combine(list(layers)).release_policy(registry), None)


def build_agent_scope(
    registry: AssuranceRegistry,
    base_layers: Sequence[PolicyLayer],
    agent_layers: Mapping[str, PolicyLayer],
) -> AgentPolicyScope:
    return AgentPolicyScope(
        union=_basis_of([*base_layers, *agent_layers.values()], registry),
        base=_basis_of(base_layers, registry),
        by_agent={
            node_id: _basis_of([*base_layers, layer], registry)
            for node_id, layer in agent_layers.items()
        },
    )


def warn_when_union_mixes_requirements(agents: Sequence[Callable[..., Any]]) -> None:
    declared: dict[str, frozenset[str]] = {}
    for agent in agents:
        spec = node_spec_of(agent)
        if spec is not None and spec.kind is NodeKind.AGENT and spec.requires:
            declared[spec.node_id] = frozenset(spec.requires)
    if len(set(declared.values())) > 1:
        warnings.warn(
            f"{MODULE}: policy_scope: 'union' makes every agent's release also satisfy "
            "the requirements declared by the other agents; pass policy_scope='agent' to judge "
            "each agent by its own requirements",
            SdkWarning,
            stacklevel=4,
        )


__all__ = [
    "AgentPolicyScope",
    "PolicyScopeMode",
    "agent_layers_of",
    "build_agent_scope",
    "require_policy_scope_mode",
    "warn_when_union_mixes_requirements",
]
