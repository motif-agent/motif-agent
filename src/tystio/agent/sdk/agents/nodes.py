import inspect
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from tystio.agent.kernel.operation import Route
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.sdk.errors import SdkError

NODE_SPEC_ATTRIBUTE = "__agent_node__"


class NodeKind(StrEnum):
    AGENT = "agent"
    BLOCK = "block"
    REGISTERED = "registered"
    VERIFIER = "verifier"


@dataclass(frozen=True)
class SourceLocation:
    file: str
    line: int

    def render(self) -> str:
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class NodeSpec:
    kind: NodeKind
    node_id: str
    name: str
    role: str | None = None
    description: str | None = None
    grants: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()
    route: Route | None = None
    dimension: str | None = None
    verifier_id: str | None = None
    verifier_version: str | None = None
    location: SourceLocation | None = None
    calls: frozenset[Route] | None = None
    permission: Permission | None = None
    calls_agents: frozenset[str] | None = None
    delegates_to: frozenset[str] | None = None


def node_id_of(function: Any) -> str:
    return f"{function.__module__}.{function.__qualname__}"


def location_of(function: Any) -> SourceLocation | None:
    defined = inspect.unwrap(function)
    try:
        file = inspect.getsourcefile(defined)
        _, line = inspect.getsourcelines(defined)
    except (OSError, TypeError):
        return None
    return None if file is None else SourceLocation(file, line)


def node_spec_of(value: Any) -> NodeSpec | None:
    spec = getattr(value, NODE_SPEC_ATTRIBUTE, None)
    return spec if isinstance(spec, NodeSpec) else None


def mark_node(target: Any, spec: NodeSpec) -> None:
    setattr(target, NODE_SPEC_ATTRIBUTE, spec)


def require_async(module: str, function: Any, decorator: str) -> None:
    if inspect.iscoroutinefunction(function):
        return
    if callable(function) and inspect.iscoroutinefunction(type(function).__call__):
        return
    name = getattr(function, "__name__", repr(function))
    raise SdkError(f"{module}: {decorator}: '{name}' must be an async function (async def)")


def route_text(route: Route) -> str:
    kind, resource, action = route
    return f"{kind}:{resource}.{action}"


__all__ = [
    "NODE_SPEC_ATTRIBUTE",
    "NodeKind",
    "NodeSpec",
    "SourceLocation",
    "location_of",
    "mark_node",
    "node_id_of",
    "node_spec_of",
    "require_async",
    "route_text",
]
