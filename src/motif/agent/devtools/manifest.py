import inspect
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from motif.agent.core.runs.clock import wall_clock
from motif.agent.devtools.app import AgentApp
from motif.agent.devtools.manifest_diagnostics import (
    configuration_diagnostics,
    policy_dimensions,
    verifier_dimensions,
)
from motif.agent.devtools.manifest_graph import Builder, Graph
from motif.agent.devtools.slots import (
    ImplementationSlot,
    check_candidate,
    implementation_of,
    route_slot,
    verifier_slot,
    version_of,
)
from motif.agent.ext.viewer import (
    AGENT_INPUT_FIELDS,
    MANIFEST_SCHEMA_VERSION,
    Diagnostic,
    ManifestError,
    display_path,
    interface_of,
)
from motif.agent.sdk.agents.nodes import (
    NodeKind,
    NodeSpec,
    SourceLocation,
    location_of,
    node_id_of,
    node_spec_of,
    route_text,
)
from motif.agent.sdk.execution.runtime import Runtime

MODULE = "devtools/manifest.py"

AGENT_LAYER_PREFIX = "agent:"
CONTEXT_PARAMETER_KINDS = frozenset({"positional_only", "positional"})
KEYWORD_PARAMETER_KINDS = frozenset({"positional", "keyword_only"})


def _location_record(location: SourceLocation | None) -> dict[str, Any] | None:
    if location is None:
        return None
    return {"file": display_path(location.file), "line": location.line}


def agent_spec(agent: Callable[..., Any]) -> NodeSpec:
    spec = node_spec_of(agent)
    if spec is None:
        target = inspect.unwrap(agent)
        return NodeSpec(
            NodeKind.AGENT, node_id_of(target), target.__name__, location=location_of(target)
        )
    if spec.kind is not NodeKind.AGENT:
        raise ManifestError(f"{MODULE}: agents: {spec.node_id} is a {spec.kind} node, not an agent")
    return spec


def _route_slots(runtime: Runtime, graph: Graph) -> dict[str, ImplementationSlot]:
    inventory = runtime.inventory()
    routes = {*inventory.routes, *inventory.components.adapters, *graph.routes}
    return {slot.slot_id: slot for slot in map(route_slot, routes)}


def _verifier_slots(runtime: Runtime, graph: Graph) -> dict[str, ImplementationSlot]:
    dimensions = verifier_dimensions(runtime) | set(graph.dimensions) | policy_dimensions(runtime)
    return {slot.slot_id: slot for slot in map(verifier_slot, dimensions)}


def _implementation_record(value: object) -> dict[str, Any]:
    return {"implementation": implementation_of(value), "version": version_of(value)}


def _active(runtime: Runtime, slot: ImplementationSlot) -> list[dict[str, Any]]:
    if slot.route is not None:
        adapter = runtime.inventory().components.adapters.get(slot.route)
        return [] if adapter is None else [_implementation_record(adapter)]
    records = [
        _implementation_record(verifier)
        for verifier in runtime.inventory().components.verifiers
        if verifier.dimension_id == slot.dimension
    ]
    return sorted(records, key=lambda r: (r["implementation"], r["version"] or ""))


def _candidates(app: AgentApp, slot: ImplementationSlot) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for candidate in app.candidates.get(slot.slot_id, ()):
        report = check_candidate(slot, candidate, app.runtime)
        records.append(
            {
                **_implementation_record(candidate),
                "compatible": report.compatible,
                "diagnostics": list(report.diagnostics),
                "snippet": report.snippet,
            }
        )
    return records


def _slot_record(app: AgentApp, slot: ImplementationSlot) -> dict[str, Any]:
    return {
        "id": slot.slot_id,
        "kind": str(slot.kind),
        "target": slot.target,
        "active": _active(app.runtime, slot),
        "candidates": _candidates(app, slot),
    }


def _node_record(spec: NodeSpec, value: Any) -> dict[str, Any]:
    return {
        "id": spec.node_id,
        "kind": str(spec.kind),
        "name": spec.name,
        "role": spec.role,
        "description": spec.description,
        "grants": sorted(spec.grants),
        "requires": sorted(spec.requires),
        "route": None if spec.route is None else route_text(spec.route),
        "dimension": spec.dimension,
        "location": _location_record(spec.location),
        "interface": interface_of(value),
        "calls": None if spec.calls is None else sorted(route_text(r) for r in spec.calls),
        "permission": (
            None
            if spec.permission is None
            else f"{spec.permission.resource}.{spec.permission.action}"
        ),
    }


def _agent_inputs(agent: Callable[..., Any]) -> list[dict[str, Any]] | None:
    interface = interface_of(agent)
    if interface is None:
        return None
    parameters = list(interface["parameters"])
    if parameters and parameters[0]["kind"] in CONTEXT_PARAMETER_KINDS:
        parameters = parameters[1:]
    return [
        {name: parameter[name] for name in AGENT_INPUT_FIELDS}
        for parameter in parameters
        if parameter["kind"] in KEYWORD_PARAMETER_KINDS
    ]


def _agent_record(spec: NodeSpec, agent: Callable[..., Any]) -> dict[str, Any]:
    target = inspect.unwrap(agent)
    return {
        "id": spec.name,
        "node_id": spec.node_id,
        "entrypoint": f"{target.__module__}:{target.__qualname__}",
        "requires": sorted(spec.requires),
        "inputs": _agent_inputs(agent),
    }


def _policy_record(runtime: Runtime) -> dict[str, Any]:
    policy = runtime.inventory().release_basis.policy
    return {
        "required_dimensions": [] if policy is None else sorted(policy.required_dimensions),
        "layers": [
            {
                "name": layer.name,
                "source": "agent" if layer.name.startswith(AGENT_LAYER_PREFIX) else "static",
            }
            for layer in runtime.inventory().components.policy_layers
        ],
        "policy_version": runtime.security_report().policy_label,
    }


def _catalog_record(block: Callable[..., Any], used: Iterable[str]) -> dict[str, Any]:
    spec = node_spec_of(block)
    if spec is None or spec.kind is not NodeKind.BLOCK:
        raise ManifestError(f"{MODULE}: catalog: {block!r} is not a @block")
    return {**_node_record(spec, block), "used": spec.node_id in used}


def build_manifest(app: AgentApp, *, generated_at: datetime | None = None) -> dict[str, Any]:
    builder = Builder()
    agents: dict[str, tuple[NodeSpec, Callable[..., Any]]] = {}
    for agent in app.agents:
        spec = agent_spec(agent)
        if spec.name in agents:
            raise ManifestError(f"{MODULE}: agents: duplicate agent name {spec.name}")
        agents[spec.name] = (spec, agent)
        builder.add(spec, agent)
    for verifier in app.runtime.inventory().components.verifiers:
        verifier_spec = node_spec_of(verifier)
        if verifier_spec is not None and verifier_spec.kind is NodeKind.VERIFIER:
            builder.add(verifier_spec, verifier)
    builder.follow()
    for verifier in app.runtime.inventory().components.verifiers:
        builder.follow_verifier(verifier)
    graph = builder.graph
    slots = {**_route_slots(app.runtime, graph), **_verifier_slots(app.runtime, graph)}
    configuration_diagnostics(app, graph, slots)
    moment = generated_at or wall_clock().replace(microsecond=0)
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": moment.isoformat(),
        "version": app.version,
        "agents": [_agent_record(*agents[name]) for name in sorted(agents)],
        "nodes": [_node_record(*graph.nodes[node_id]) for node_id in sorted(graph.nodes)],
        "slots": [_slot_record(app, slots[slot_id]) for slot_id in sorted(slots)],
        "edges": [
            {
                "from": source,
                "to": target,
                "certainty": str(certainty),
                "kinds": sorted(graph.edge_kinds.get((source, target), ())),
            }
            for (source, target), certainty in sorted(graph.edges.items())
        ],
        "policy": _policy_record(app.runtime),
        "catalog": sorted(
            (_catalog_record(block, graph.nodes) for block in app.catalog),
            key=lambda entry: str(entry["id"]),
        ),
        "diagnostics": [d.record() for d in sorted(graph.diagnostics, key=Diagnostic.order)],
    }


__all__ = ["agent_spec", "build_manifest"]
