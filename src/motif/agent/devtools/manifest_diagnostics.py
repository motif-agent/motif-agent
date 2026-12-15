import ast
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType

import motif.agent.ext.viewer  # noqa: F401 -- names the 'viewer' extra when it is missing
from motif.agent.devtools.app import AgentApp
from motif.agent.devtools.manifest_graph import Graph
from motif.agent.devtools.slots import VERIFIER_SLOT_PREFIX
from motif.agent.sdk.agents.nodes import route_text
from motif.agent.sdk.execution.runtime import Runtime
from motif.viewer.analysis import definition_of, display_path

HTTP_CLIENT_KEYWORD_SDK_CLIENTS = frozenset(
    {
        "Anthropic",
        "AsyncAnthropic",
        "OpenAI",
        "AsyncOpenAI",
        "AzureOpenAI",
        "AsyncAzureOpenAI",
        "OpenAIProvider",
        "AnthropicProvider",
    }
)
HTTP_CLIENT_HELPERS = MappingProxyType(
    {
        "Anthropic": "anthropic_client(ctx)",
        "AsyncAnthropic": "anthropic_client(ctx)",
        "OpenAIProvider": "openai_provider(ctx) from motif.agent.bridge.pydantic_ai",
    }
)
MEDIATED_CLIENT_KEYWORD = "http_client"
MEDIATED_CLIENT_FACTORIES = frozenset({"client"})
HELPER_SDK_CLIENTS = MappingProxyType(
    {
        "Mistral": "mistral",
        "ClientV2": "cohere",
        "AsyncClientV2": "cohere",
    }
)
QUALIFIED_SDK_CLIENTS = MappingProxyType(
    {
        ("genai", "Client"): "gemini",
        ("cohere", "Client"): "cohere",
        ("cohere", "AsyncClient"): "cohere",
        ("ollama", "Client"): "ollama",
        ("ollama", "AsyncClient"): "ollama",
    }
)


def verifier_dimensions(runtime: Runtime) -> set[str]:
    return {verifier.dimension_id for verifier in runtime.components.verifiers}


def policy_dimensions(runtime: Runtime) -> set[str]:
    policy = runtime.release_basis().policy
    return set() if policy is None else set(policy.referenced_dimensions)


def configuration_diagnostics(app: AgentApp, graph: Graph, slot_ids: Iterable[str]) -> None:
    runtime = app.runtime
    _route_diagnostics(runtime, graph)
    _scope_diagnostics(graph)
    _client_diagnostics(graph)
    _dimension_diagnostics(runtime, graph)
    basis = runtime.release_basis()
    if basis.policy is None or basis.denial is not None:
        graph.report(
            "error",
            "release_policy_unavailable",
            "No release policy is available, so every release is withheld "
            f"({basis.denial or 'no policy'}).",
            None,
        )
    known = set(slot_ids)
    for slot_id in sorted(set(app.candidates) - known):
        graph.report(
            "error",
            "candidate_slot_unknown",
            f"The slot {slot_id} that the candidate names is not in the manifest.",
            None,
        )


def _route_diagnostics(runtime: Runtime, graph: Graph) -> None:
    registered = runtime.kernel.registered_routes()
    for route, sources in graph.routes.items():
        if route not in registered:
            for source in sources:
                graph.report(
                    "error",
                    "route_unregistered",
                    f"The route {route_text(route)} is not registered with the runtime, "
                    "so it is refused at run time.",
                    source,
                )
    for route in registered - set(graph.routes):
        graph.report(
            "info",
            "route_unreferenced",
            f"The route {route_text(route)} is registered but the analysed code does not use it. "
            "Dynamic calls and routes built from non-literal arguments are not analysed.",
            route_text(route),
        )


def _reachable_nodes(graph: Graph, start: str) -> set[str]:
    reached = {start}
    pending = [start]
    while pending:
        current = pending.pop()
        for source, target in graph.edges:
            if source == current and target in graph.nodes and target not in reached:
                reached.add(target)
                pending.append(target)
    return reached


def _scope_diagnostics(graph: Graph) -> None:
    for spec, _ in graph.nodes.values():
        if spec.calls is None:
            continue
        reached = _reachable_nodes(graph, spec.node_id)
        for inner_id in sorted(reached - {spec.node_id}):
            inner = graph.nodes[inner_id][0]
            beyond = sorted(route_text(r) for r in (inner.calls or frozenset()) - spec.calls)
            if beyond:
                graph.report(
                    "warning",
                    "scope_conflict",
                    f"{', '.join(beyond)} in the call scope of {inner.name} "
                    "is outside the scope of "
                    f"{spec.name}, so it cannot be used when run through {spec.name}.",
                    inner_id,
                )
        for route, sources in graph.routes.items():
            if route in spec.calls:
                continue
            for source in sources & reached:
                graph.report(
                    "warning",
                    "call_outside_scope",
                    f"The route {route_text(route)} is outside the call scope (calls) "
                    f"of {spec.name}, "
                    "so it is refused at run time with node_scope.",
                    source,
                )


def _callee_name(call: ast.Call) -> str | None:
    callee = call.func
    return callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)


def _client_name(call: ast.Call) -> str | None:
    name = _callee_name(call)
    return name if name in HTTP_CLIENT_KEYWORD_SDK_CLIENTS else None


def _imported(file: str) -> Mapping[str, str]:
    """Each name the module imports, mapped to the dotted path it stands for."""
    try:
        tree = ast.parse(Path(file).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return {}
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names[alias.asname or alias.name.partition(".")[0]] = (
                    alias.name if alias.asname else alias.name.partition(".")[0]
                )
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def _dotted(callee: ast.expr, imported: Mapping[str, str]) -> list[str] | None:
    parts: list[str] = []
    while isinstance(callee, ast.Attribute):
        parts.insert(0, callee.attr)
        callee = callee.value
    if not isinstance(callee, ast.Name):
        return None
    return [*imported.get(callee.id, callee.id).split("."), *parts]


def _helper_of(call: ast.Call, imported: Mapping[str, str]) -> tuple[str, str] | None:
    """The client and its mediating helper; a generic name such as ``Client`` needs its module."""
    path = _dotted(call.func, imported)
    if path is None:
        return None
    name = path[-1]
    if name in HELPER_SDK_CLIENTS:
        return name, HELPER_SDK_CLIENTS[name]
    if len(path) > 1:
        helper = QUALIFIED_SDK_CLIENTS.get((path[-2], name))
        if helper is not None:
            return f"{path[-2]}.{name}", helper
    return None


def _mediated(call: ast.Call) -> bool:
    """Only an ``http_client=`` that is a direct call to a mediated factory, ``http.client``."""
    for keyword in call.keywords:
        if keyword.arg == MEDIATED_CLIENT_KEYWORD:
            value = keyword.value
            return isinstance(value, ast.Call) and _callee_name(value) in MEDIATED_CLIENT_FACTORIES
    return False


def _client_diagnostics(graph: Graph) -> None:
    for spec, value in graph.nodes.values():
        found = definition_of(value) if callable(value) else None
        if found is None:
            continue
        tree, file, first_line = found
        imported = _imported(file)
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            message = _unmediated_message(
                call, imported, f"{display_path(file)}:{first_line + call.lineno - 1}"
            )
            if message is not None:
                graph.report("warning", "unmediated_client", message, spec.node_id)


def _unmediated_message(call: ast.Call, imported: Mapping[str, str], where: str) -> str | None:
    name = _client_name(call)
    if name is not None:
        if _mediated(call):
            return None
        helper = HTTP_CLIENT_HELPERS.get(name)
        advice = "Pass" if helper is None else f"Make the client with {helper}, or pass"
        return (
            f"{name}(...) is created without a mediated http_client, so SDK requests "
            f"bypass mediation ({where}). {advice} http_client=http.client(ctx, provider)."
        )
    found = _helper_of(call, imported)
    if found is None:
        return None
    name, helper = found
    return (
        f"{name}(...) is created directly, so SDK requests bypass mediation ({where}). "
        f"Make the client with {helper}_client(ctx) from motif.agent.bridge.{helper}."
    )


def _dimension_diagnostics(runtime: Runtime, graph: Graph) -> None:
    verified = verifier_dimensions(runtime)
    for dimension, sources in graph.dimensions.items():
        if dimension not in verified:
            for source in sources:
                graph.report(
                    "error",
                    "verifier_missing",
                    f"No verifier is registered for the dimension {dimension}.",
                    source,
                )
    for dimension in policy_dimensions(runtime) - verified:
        graph.report(
            "error",
            "required_dimension_without_verifier",
            f"The policy requires the dimension {dimension} but no verifier is registered, "
            "so releases are withheld.",
            f"{VERIFIER_SLOT_PREFIX}{dimension}",
        )


__all__ = ["configuration_diagnostics", "policy_dimensions", "verifier_dimensions"]
