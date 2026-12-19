import inspect
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tystio.agent.sdk.agents.nodes import NodeKind, NodeSpec, location_of, node_id_of, node_spec_of
from tystio.agent.sdk.execution.runtime import Runtime

MODULE = "devtools/app.py"


class AppLoadError(Exception): ...


@dataclass(frozen=True)
class AgentApp:
    runtime: Runtime
    agents: Sequence[Callable[..., Any]]
    candidates: Mapping[str, Sequence[object]] = field(default_factory=dict)
    version: str | None = None
    audit_path: str | Path | None = None
    catalog: Sequence[Callable[..., Any]] = ()
    span_path: str | Path | None = None


def load_app(reference: str) -> AgentApp:
    # Why: AgentApp is built by every App; only loading one by reference needs tystio-viewer.
    from tystio.agent.ext.viewer import ReferenceLoadError, load_reference

    try:
        factory = load_reference(reference, expected="'module:function' returning an AgentApp")
    except ReferenceLoadError as error:
        raise AppLoadError(f"{MODULE}: {reference}: {error.reason}") from error
    if not callable(factory):
        raise AppLoadError(f"{MODULE}: {reference}: is not callable")
    app = factory()
    if not isinstance(app, AgentApp):
        raise AppLoadError(f"{MODULE}: {reference}: returned {type(app).__name__}, not AgentApp")
    return app


def agent_spec(agent: Callable[..., Any]) -> NodeSpec:
    """The node of an agent: its ``@agent`` spec, or one named after the bare function."""
    spec = node_spec_of(agent)
    if spec is None:
        target = inspect.unwrap(agent)
        return NodeSpec(
            NodeKind.AGENT, node_id_of(target), target.__name__, location=location_of(target)
        )
    if spec.kind is not NodeKind.AGENT:
        raise AppLoadError(f"{MODULE}: agents: {spec.node_id} is a {spec.kind} node, not an agent")
    return spec


def agents_by_name(app: AgentApp) -> dict[str, tuple[NodeSpec, Callable[..., Any]]]:
    """Each agent of ``app`` by its node name; two agents with one name are refused."""
    agents: dict[str, tuple[NodeSpec, Callable[..., Any]]] = {}
    for agent in app.agents:
        spec = agent_spec(agent)
        if spec.name in agents:
            raise AppLoadError(f"{MODULE}: agents: duplicate agent name {spec.name}")
        agents[spec.name] = (spec, agent)
    return agents


__all__ = ["AgentApp", "AppLoadError", "agent_spec", "agents_by_name", "load_app"]
