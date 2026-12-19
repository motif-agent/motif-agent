import inspect
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

from tystio.agent.devtools.slots import VERIFIER_SLOT_PREFIX, implementation_of
from tystio.agent.ext.analysis.calls import CallSite, call_graph_facts
from tystio.agent.ext.analysis.facts import AnalysisError, CallFact, Certainty, EdgeKind, FactKind
from tystio.agent.ext.viewer import (
    UNRESOLVED_TARGET_PREFIX,
    Diagnostic,
    display_path,
    is_local,
    resolve,
    strengthen_edge,
)
from tystio.agent.kernel.operation import OperationKind, Route
from tystio.agent.sdk.agents.nodes import NodeKind, NodeSpec, node_spec_of, route_text
from tystio.agent.sdk.agents.verifiers import FunctionVerifier

FOLLOWED_KINDS = frozenset({NodeKind.AGENT, NodeKind.BLOCK})
TARGET_FACT_KINDS = frozenset({FactKind.TOOL, FactKind.DELEGATE})
DECLARED_API_KINDS = frozenset(
    {FactKind.TOOL, FactKind.MODEL, FactKind.PARALLEL, FactKind.DELEGATE}
)
THIRD_PARTY_DIRECTORIES = frozenset({"site-packages", "dist-packages"})


@dataclass
class Graph:
    nodes: dict[str, tuple[NodeSpec, Any]] = field(default_factory=dict)
    edges: dict[tuple[str, str], Certainty] = field(default_factory=dict)
    edge_kinds: dict[tuple[str, str], set[EdgeKind]] = field(default_factory=dict)
    routes: dict[Route, set[str]] = field(default_factory=dict)
    dimensions: dict[str, set[str]] = field(default_factory=dict)
    diagnostics: set[Diagnostic] = field(default_factory=set)

    def edge(self, source: str, target: str, certainty: Certainty) -> None:
        strengthen_edge(self.edges, source, target, certainty)

    def node_edge(
        self, source: str, target: NodeSpec, certainty: Certainty, kind: EdgeKind
    ) -> None:
        self.edge(source, target.node_id, certainty)
        if target.kind is NodeKind.AGENT:
            self.edge_kinds.setdefault((source, target.node_id), set()).add(kind)

    def route(self, source: str, route: Route, certainty: Certainty) -> None:
        self.routes.setdefault(route, set()).add(source)
        self.edge(source, route_text(route), certainty)

    def dimension(self, source: str, dimension: str, certainty: Certainty) -> None:
        self.dimensions.setdefault(dimension, set()).add(source)
        self.edge(source, f"{VERIFIER_SLOT_PREFIX}{dimension}", certainty)

    def report(self, level: str, code: str, message: str, node_id: str | None) -> None:
        self.diagnostics.add(Diagnostic(level, code, message, node_id))


def _site_location(site: CallSite) -> str:
    return f"{display_path(site.location.file)}:{site.location.line}"


def _carried_route(value: object) -> Route | None:
    if node_spec_of(value) is not None:
        return None
    try:
        route = getattr(value, "route", None)
    except Exception:  # noqa: BLE001 -- a route that cannot be read is left out of the manifest
        return None
    carried = (
        isinstance(route, tuple)
        and len(route) == 3
        and isinstance(route[0], OperationKind)
        and isinstance(route[1], str)
        and isinstance(route[2], str)
    )
    return cast(Route, route) if carried else None


def _routes_passed(function: Any, site: CallSite) -> list[Route]:
    routes: list[Route] = []
    for path in site.argument_paths:
        resolved, value = resolve(function, path)
        route = _carried_route(value) if resolved else None
        if route is not None:
            routes.append(route)
    return routes


def _is_dynamic_dispatch(function: Any, site: CallSite) -> bool:
    path = site.dotted_path
    if not path:
        return True
    if is_local(function, path[0]):
        return len(path) == 1 or site.awaited
    return True


def _project_function(value: object) -> Any:
    if inspect.ismethod(value):
        value = value.__func__
    if not inspect.isfunction(value):
        return None
    function = inspect.unwrap(value)
    try:
        file = inspect.getsourcefile(function)
    except TypeError:
        return None
    if file is None:
        return None
    path = Path(file).resolve()
    inside = path.is_relative_to(Path.cwd().resolve())
    return function if inside and not THIRD_PARTY_DIRECTORIES.intersection(path.parts) else None


def _inside(outer: CallSite, site: CallSite) -> CallSite:
    if not outer.conditional:
        return site
    certainty = Certainty.POSSIBLE if site.certainty is Certainty.CONFIRMED else site.certainty
    return replace(site, conditional=True, certainty=certainty)


def _positional(site: CallSite) -> Certainty:
    return Certainty.POSSIBLE if site.conditional else Certainty.CONFIRMED


class Builder:
    def __init__(self) -> None:
        self.graph = Graph()
        self._pending: list[tuple[NodeSpec, Any]] = []

    def add(self, spec: NodeSpec, value: Any) -> None:
        if spec.node_id in self.graph.nodes:
            return
        self.graph.nodes[spec.node_id] = (spec, value)
        if spec.route is not None:
            self.graph.route(spec.node_id, spec.route, Certainty.CONFIRMED)
        dimensions = {*spec.grants, *([spec.dimension] if spec.dimension else [])}
        for dimension in dimensions:
            self.graph.dimension(spec.node_id, dimension, Certainty.CONFIRMED)
        if spec.kind in FOLLOWED_KINDS:
            self._pending.append((spec, value))

    def follow(self) -> None:
        while self._pending:
            spec, value = self._pending.pop()
            sites = self._sites(spec.node_id, spec.name, value, verification_calls=False)
            function = inspect.unwrap(value)
            for site in sites:
                self._site(spec, function, site)

    def follow_verifier(self, verifier: Any) -> None:
        spec = node_spec_of(verifier)
        if spec is not None and spec.kind is NodeKind.VERIFIER:
            source, name = spec.node_id, spec.name
        else:
            source, name = (
                f"{VERIFIER_SLOT_PREFIX}{verifier.dimension_id}",
                implementation_of(verifier),
            )
        check = _verification_check(verifier)
        if check is None:
            return
        for site in self._sites(source, name, check, verification_calls=True):
            if site.fact is not None:
                self._context_site(source, site, site.fact)

    def _sites(
        self, source: str, name: str, value: Any, *, verification_calls: bool
    ) -> tuple[CallSite, ...]:
        try:
            return call_graph_facts(value, verification_calls=verification_calls)
        except (AnalysisError, OSError, SyntaxError):
            self.graph.report(
                "warning",
                "source_unavailable",
                f"The source of {name} cannot be read, so its calls were not analysed.",
                source,
            )
            return ()

    def _site(
        self,
        caller: NodeSpec,
        function: Any,
        site: CallSite,
        walked: frozenset[int] = frozenset(),
    ) -> None:
        if site.fact is not None:
            self._context_site(caller.node_id, site, site.fact, function)
            return
        resolved, value = resolve(function, site.dotted_path)
        if resolved:
            spec = node_spec_of(value)
            if spec is None:
                self._walk_helper(caller, value, site, walked)
                return
            certainty = _positional(site)
            self.add(spec, value)
            self.graph.node_edge(caller.node_id, spec, certainty, EdgeKind.CALL)
            for route in _routes_passed(function, site):
                self.graph.route(caller.node_id, route, certainty)
            if certainty is Certainty.POSSIBLE:
                self.graph.report(
                    "info",
                    "conditional_call",
                    f"{spec.name} is called from {caller.name} only inside a condition, loop or "
                    f"exception handler ({_site_location(site)}).",
                    spec.node_id,
                )
            return
        if _is_dynamic_dispatch(function, site):
            self._unresolved(
                caller.node_id,
                site,
                "dynamic_dispatch",
                f"The target of the call {site.expression} cannot be determined statically "
                f"({_site_location(site)}).",
            )

    def _walk_helper(
        self, caller: NodeSpec, value: object, site: CallSite, walked: frozenset[int]
    ) -> None:
        helper = _project_function(value)
        if helper is None or id(helper.__code__) in walked:
            return
        try:
            sites = call_graph_facts(helper)
        except (AnalysisError, OSError, SyntaxError):
            return
        walked = walked | {id(helper.__code__)}
        for inner in sites:
            self._site(caller, helper, _inside(site, inner), walked)

    def _unresolved(self, caller_id: str, site: CallSite, code: str, message: str) -> None:
        target = f"{UNRESOLVED_TARGET_PREFIX}{site.expression}"
        self.graph.edge(caller_id, target, Certainty.UNRESOLVED)
        self.graph.report("warning", code, message, caller_id)

    def _context_site(
        self, caller_id: str, site: CallSite, fact: CallFact, function: Any = None
    ) -> None:
        if fact.unresolved_reason is not None:
            if fact.kind in DECLARED_API_KINDS:
                detail = fact.unresolved_reason
            elif fact.kind is FactKind.CONTEXT_USE:
                detail = "it uses the context in a way the analyser does not follow"
            else:
                detail = (
                    "its arguments are not string literals or module constants, "
                    "so the target is unknown"
                )
            self._unresolved(
                caller_id,
                site,
                f"unresolved_{fact.kind.value}",
                f"{site.expression}: {detail} ({_site_location(site)}).",
            )
            return
        certainty = _positional(site)
        if fact.kind in TARGET_FACT_KINDS and function is not None:
            self._target_site(caller_id, site, fact, function, certainty=certainty)
        elif fact.route is not None:
            self.graph.route(caller_id, fact.route, certainty)
        elif fact.dimension is not None:
            self.graph.dimension(caller_id, fact.dimension, certainty)

    def _target_site(
        self, caller_id: str, site: CallSite, fact: CallFact, function: Any, *, certainty: Certainty
    ) -> None:
        resolved, value = resolve(function, fact.target)
        spec = node_spec_of(value) if resolved else None
        if spec is None:
            return
        self.add(spec, value)
        if fact.kind is FactKind.DELEGATE:
            self.graph.node_edge(caller_id, spec, certainty, EdgeKind.DELEGATE)
            self._check_delegation(caller_id, spec, site)
        else:
            self.graph.edge(caller_id, spec.node_id, certainty)

    def _check_delegation(self, caller_id: str, target: NodeSpec, site: CallSite) -> None:
        caller = self.graph.nodes.get(caller_id)
        if caller is None or caller[0].kind is not NodeKind.AGENT:
            return
        if target.node_id not in (caller[0].delegates_to or frozenset()):
            self.graph.report(
                "warning",
                "delegation_not_declared",
                f"{caller[0].name} delegates to {target.name} but does not list it in "
                f"delegates_to, so the delegation is refused at run time "
                f"({_site_location(site)}).",
                caller_id,
            )


def _verification_check(verifier: Any) -> Any:
    if isinstance(verifier, FunctionVerifier):
        check = inspect.unwrap(cast(Callable[..., Any], verifier))
        return check if verifier.mediated else None
    return getattr(verifier, "verify", None)


__all__ = ["Builder", "Graph"]
