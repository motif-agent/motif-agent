import ast
from collections.abc import Iterable

from motif.viewer.analysis import definition_of, display_path

from motif.agent.devtools.app import AgentApp
from motif.agent.devtools.manifest_graph import Graph
from motif.agent.devtools.slots import VERIFIER_SLOT_PREFIX
from motif.agent.sdk.nodes import route_text
from motif.agent.sdk.runtime import Runtime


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
            f"송출 정책을 사용할 수 없어 모든 송출이 보류됩니다({basis.denial or '정책 없음'}).",
            None,
        )
    known = set(slot_ids)
    for slot_id in sorted(set(app.candidates) - known):
        graph.report(
            "error",
            "candidate_slot_unknown",
            f"후보가 가리키는 슬롯 {slot_id}가 매니페스트에 없습니다.",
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
                    f"{route_text(route)} 경로가 런타임에 등록되어 있지 않아 실행 시 거부됩니다.",
                    source,
                )
    for route in registered - set(graph.routes):
        graph.report(
            "info",
            "route_unreferenced",
            f"{route_text(route)} 경로는 등록되어 있지만 분석한 코드가 참조하지 않습니다. "
            "동적 호출과 리터럴이 아닌 인자로 만든 경로는 분석하지 않습니다.",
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
                    f"{inner.name}의 호출 범위 중 {', '.join(beyond)}는 {spec.name}의 범위 밖이라 "
                    f"{spec.name}를 거쳐 실행하면 쓸 수 없습니다.",
                    inner_id,
                )
        for route, sources in graph.routes.items():
            if route in spec.calls:
                continue
            for source in sources & reached:
                graph.report(
                    "warning",
                    "call_outside_scope",
                    f"{route_text(route)} 경로는 {spec.name}의 호출 범위(calls) 밖이라 "
                    "실행 시 node_scope로 거부됩니다.",
                    source,
                )


HTTP_CLIENT_KEYWORD_SDK_CLIENTS = frozenset(
    {"Anthropic", "AsyncAnthropic", "OpenAI", "AsyncOpenAI"}
)
MEDIATED_CLIENT_KEYWORD = "http_client"


def _client_name(call: ast.Call) -> str | None:
    callee = call.func
    name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
    return name if name in HTTP_CLIENT_KEYWORD_SDK_CLIENTS else None


def _client_diagnostics(graph: Graph) -> None:
    for spec, value in graph.nodes.values():
        found = definition_of(value) if callable(value) else None
        if found is None:
            continue
        tree, file, first_line = found
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            name = _client_name(call)
            if name is None or any(k.arg == MEDIATED_CLIENT_KEYWORD for k in call.keywords):
                continue
            where = f"{display_path(file)}:{first_line + call.lineno - 1}"
            graph.report(
                "warning",
                "unmediated_client",
                f"{name}(...)가 http_client 없이 만들어져 SDK 요청이 중재를 지나지 않습니다"
                f"({where}). MediatedHttp(...).client(ctx)를 넘기세요.",
                spec.node_id,
            )


def _dimension_diagnostics(runtime: Runtime, graph: Graph) -> None:
    verified = verifier_dimensions(runtime)
    for dimension, sources in graph.dimensions.items():
        if dimension not in verified:
            for source in sources:
                graph.report(
                    "error",
                    "verifier_missing",
                    f"차원 {dimension}에 등록된 검증기가 없습니다.",
                    source,
                )
    for dimension in policy_dimensions(runtime) - verified:
        graph.report(
            "error",
            "required_dimension_without_verifier",
            f"정책이 차원 {dimension}를 요구하지만 등록된 검증기가 없어 송출이 보류됩니다.",
            f"{VERIFIER_SLOT_PREFIX}{dimension}",
        )
