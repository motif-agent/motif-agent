from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from devtools_support import ModuleWriter, module_writer
from tystio.agent.devtools.app import AgentApp
from tystio.agent.devtools.manifest import build_manifest
from tystio.agent.devtools.manifest_graph import Builder, Graph
from tystio.agent.ext.analysis.facts import Certainty
from tystio.agent.sdk import OperationKind, Verdict, node_spec_of, verifier
from tystio.viewer.analysis import display_path


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    yield from module_writer(tmp_path, monkeypatch)


HEADER = """
from typing import Any

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import (
    MODEL_ACTION,
    Context,
    OperationKind,
    Runtime,
    Verdict,
    agent,
    block,
    register,
    verifier,
)


async def echo(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": "x"}
"""


def manifest_of(module: ModuleType) -> dict[str, Any]:
    app = module.build()
    assert isinstance(app, AgentApp)
    return build_manifest(app)


def edges(manifest: dict[str, Any]) -> dict[tuple[str, str], str]:
    return {(e["from"], e["to"]): e["certainty"] for e in manifest["edges"]}


def found(manifest: dict[str, Any], code: str) -> list[dict[str, Any]]:
    return [d for d in manifest["diagnostics"] if d["code"] == code]


def line_of(module: ModuleType, text: str) -> str:
    file = str(module.__file__)
    lines = Path(file).read_text(encoding="utf-8").splitlines()
    number = next(n for n, line in enumerate(lines, 1) if line.strip() == text)
    return f"{display_path(file)}:{number}"


def test_calls_to_blocks_tools_and_routes_become_edges(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@register("documents", "search")
async def search(query: str) -> dict[str, Any]:
    return {"hits": []}


@block
async def lookup(ctx: Context, query: str) -> dict[str, Any]:
    found = await search(ctx, "effect-1", query)
    await ctx.call("documents", "search", {"query": query})
    return found


@agent
async def chat(ctx: Context, query: str) -> dict[str, Any]:
    await lookup(ctx, query)
    await ctx.invoke(OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {})
    await ctx.verify("demo.tone", {})
    return await ctx.release({})


def build() -> AgentApp:
    runtime = Runtime.development(models={"chat-model": echo}, registered=[search])
    return AgentApp(runtime=runtime, agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert edges(manifest) == {
        (f"{name}.chat", f"{name}.lookup"): "confirmed",
        (f"{name}.chat", "model_call:chat-model.complete"): "confirmed",
        (f"{name}.chat", "verifier:demo.tone"): "confirmed",
        (f"{name}.lookup", f"{name}.search"): "confirmed",
        (f"{name}.lookup", "tool_call:documents.search"): "confirmed",
        (f"{name}.search", "tool_call:documents.search"): "confirmed",
    }
    nodes = {node["id"]: node for node in manifest["nodes"]}
    assert nodes[f"{name}.search"]["kind"] == "registered"
    assert nodes[f"{name}.search"]["route"] == "tool_call:documents.search"
    slot = next(s for s in manifest["slots"] if s["id"] == "tool_call:documents.search")
    assert slot["kind"] == "tool"
    assert slot["active"] == [{"implementation": f"{name}.search", "version": None}]


def test_calls_inside_an_unmarked_project_helper_are_credited_to_the_caller(
    modules: ModuleWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    module = modules.load(
        HEADER
        + """
@register("documents", "search")
async def search(query: str) -> dict[str, Any]:
    return {"hits": []}


def fetch(ctx: Context, query: str) -> Any:
    return search(ctx, query)


async def ask(ctx: Context) -> Any:
    await ctx.invoke(OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {})
    return await again(ctx)


async def again(ctx: Context) -> Any:
    return await ask(ctx)


@agent
async def chat(ctx: Context, query: str, flag: bool) -> dict[str, Any]:
    await fetch(ctx, query)
    if flag:
        await ask(ctx)
    return await ctx.release({})


def build() -> AgentApp:
    runtime = Runtime.development(models={"chat-model": echo}, registered=[search])
    return AgentApp(runtime=runtime, agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert edges(manifest) == {
        (f"{name}.chat", f"{name}.search"): "confirmed",
        (f"{name}.chat", "model_call:chat-model.complete"): "possible",
        (f"{name}.search", "tool_call:documents.search"): "confirmed",
    }
    assert found(manifest, "route_unreferenced") == []


def test_an_unmarked_helper_outside_the_project_is_not_followed(
    modules: ModuleWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    module = modules.load(
        HEADER
        + """
@register("documents", "search")
async def search(query: str) -> dict[str, Any]:
    return {"hits": []}


def fetch(ctx: Context, query: str) -> Any:
    return search(ctx, query)


@agent
async def chat(ctx: Context, query: str) -> dict[str, Any]:
    await fetch(ctx, query)
    return await ctx.release({})


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(registered=[search]), agents=[chat])
"""
    )
    manifest = manifest_of(module)
    assert edges(manifest) == {}
    assert [d["node_id"] for d in found(manifest, "route_unreferenced")] == [
        "tool_call:documents.search"
    ]


def test_a_call_inside_a_condition_is_only_possible(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@block
async def maybe(ctx: Context) -> dict[str, Any]:
    return {}


@agent
async def chat(ctx: Context, flag: bool) -> dict[str, Any]:
    if flag:
        await maybe(ctx)
    for _ in range(2):
        await ctx.invoke(OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {})
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(models={"chat-model": echo}), agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert edges(manifest) == {
        (f"{name}.chat", f"{name}.maybe"): "possible",
        (f"{name}.chat", "model_call:chat-model.complete"): "possible",
    }
    assert found(manifest, "conditional_call") == [
        {
            "level": "info",
            "code": "conditional_call",
            "message": "maybe is called from chat only inside a condition, loop or exception "
            f"handler ({line_of(module, 'await maybe(ctx)')}).",
            "node_id": f"{name}.maybe",
        }
    ]


def test_an_unconditional_call_strengthens_a_possible_edge(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@block
async def step(ctx: Context) -> dict[str, Any]:
    return {}


@agent
async def chat(ctx: Context, flag: bool) -> dict[str, Any]:
    if flag:
        await step(ctx)
    return await step(ctx)


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[chat])
"""
    )
    name = module.__name__
    assert edges(manifest_of(module)) == {(f"{name}.chat", f"{name}.step"): "confirmed"}


def test_graph_edges_keep_the_strongest_certainty() -> None:
    graph = Graph()
    graph.edge("a", "b", Certainty.CONFIRMED)
    graph.edge("a", "b", Certainty.POSSIBLE)
    graph.edge("a", "c", Certainty.UNRESOLVED)
    graph.edge("a", "c", Certainty.POSSIBLE)
    assert graph.edges == {("a", "b"): Certainty.CONFIRMED, ("a", "c"): Certainty.POSSIBLE}


def test_routes_carried_by_arguments_are_attributed_to_the_caller(
    modules: ModuleWriter,
) -> None:
    module = modules.load(
        HEADER
        + """
class Handle:
    route = (OperationKind.TOOL_CALL, "mail", "send")


class Shapeless:
    route = ("tool_call", "mail", "send")


class Exploding:
    @property
    def route(self) -> Any:
        raise RuntimeError("no route")


HANDLE = Handle()
SHAPELESS = Shapeless()
EXPLODING = Exploding()


@register("documents", "search")
async def search(query: str) -> dict[str, Any]:
    return {}


@block
async def use(ctx: Context, *handles: Any) -> dict[str, Any]:
    return {}


@agent
async def chat(ctx: Context) -> dict[str, Any]:
    return await use(ctx, HANDLE, SHAPELESS, EXPLODING, missing_name, search)


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(registered=[search]), agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert edges(manifest) == {
        (f"{name}.chat", f"{name}.use"): "confirmed",
        (f"{name}.chat", "tool_call:mail.send"): "confirmed",
    }
    assert [d["node_id"] for d in found(manifest, "route_unregistered")] == [f"{name}.chat"]


def test_dynamic_dispatch_is_an_unresolved_edge(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@block
async def step(ctx: Context) -> dict[str, Any]:
    return {}


STEPS = [step]


@agent
async def chat(ctx: Context, handler: Any) -> dict[str, Any]:
    await handler(ctx)
    await STEPS[0](ctx)
    await not_defined_anywhere(ctx)
    len("plain builtin")
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert edges(manifest) == {
        (f"{name}.chat", "unresolved:handler"): "unresolved",
        (f"{name}.chat", "unresolved:STEPS[0]"): "unresolved",
        (f"{name}.chat", "unresolved:not_defined_anywhere"): "unresolved",
    }
    messages = sorted(d["message"] for d in found(manifest, "dynamic_dispatch"))
    assert messages == [
        "The target of the call STEPS[0] cannot be determined statically "
        f"({line_of(module, 'await STEPS[0](ctx)')}).",
        "The target of the call handler cannot be determined statically "
        f"({line_of(module, 'await handler(ctx)')}).",
        "The target of the call not_defined_anywhere cannot be determined statically "
        f"({line_of(module, 'await not_defined_anywhere(ctx)')}).",
    ]
    assert {d["node_id"] for d in found(manifest, "dynamic_dispatch")} == {f"{name}.chat"}


def test_context_calls_with_non_literal_targets_are_unresolved(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@agent
async def chat(ctx: Context, model: str, dimension: str) -> dict[str, Any]:
    await ctx.invoke(OperationKind.MODEL_CALL, model, MODEL_ACTION, {})
    await ctx.verify(dimension, {})
    await ctx.call(model, "run", {})
    await ctx.teleport()
    return {"run": ctx.run_id}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert set(edges(manifest)) == {
        (f"{name}.chat", "unresolved:ctx.invoke"),
        (f"{name}.chat", "unresolved:ctx.verify"),
        (f"{name}.chat", "unresolved:ctx.call"),
        (f"{name}.chat", "unresolved:ctx.teleport"),
    }
    invoke_line = "await ctx.invoke(OperationKind.MODEL_CALL, model, MODEL_ACTION, {})"
    literal = "its arguments are not string literals or module constants, so the target is unknown"
    assert [d["message"] for d in found(manifest, "unresolved_invoke")] == [
        f"ctx.invoke: {literal} ({line_of(module, invoke_line)})."
    ]
    assert len(found(manifest, "unresolved_verify")) == 1
    assert len(found(manifest, "unresolved_call")) == 1
    assert [d["message"] for d in found(manifest, "unresolved_context_use")] == [
        "ctx.teleport: it uses the context in a way the analyser does not follow "
        f"({line_of(module, 'await ctx.teleport()')})."
    ]


def test_an_agent_without_readable_source_is_reported(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
namespace: dict[str, Any] = {"Context": Context, "agent": agent}
exec(
    compile(
        "@agent\\nasync def hidden(ctx: Context) -> None:\\n    return None\\n",
        "<generated>",
        "exec",
    ),
    namespace,
)
hidden = namespace["hidden"]


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[hidden])
"""
    )
    hidden = node_spec_of(module.hidden)
    assert hidden is not None
    manifest = manifest_of(module)
    assert found(manifest, "source_unavailable") == [
        {
            "level": "warning",
            "code": "source_unavailable",
            "message": "The source of hidden cannot be read, so its calls were not analysed.",
            "node_id": hidden.node_id,
        }
    ]
    [node] = manifest["nodes"]
    assert (node["location"], node["interface"]) == (None, None)


def test_verifier_calls_are_followed(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@verifier("demo.judged", mediated=True)
async def judged(calls: Any, subject: Any, evidence: Any) -> Verdict:
    await calls.invoke("judge-model", "score", {})
    await calls.lookup("facts", "find", {})
    await calls.invoke(subject, "score", {})
    await calls.forget()
    return Verdict.PASS


@verifier("demo.rule")
def rule(subject: Any, evidence: Any) -> Verdict:
    return Verdict.PASS


class Graded:
    verifier_id = "graded"
    verifier_version = "3"
    dimension_id = "demo.graded"

    async def verify(self, calls: Any, subject: Any, evidence: Any) -> Verdict:
        await calls.invoke("grader", "grade", {})
        return Verdict.PASS


class Opaque:
    verifier_id = "opaque"
    verifier_version = "1"
    dimension_id = "demo.opaque"


@agent
async def chat(ctx: Context) -> dict[str, Any]:
    return {}


def build() -> AgentApp:
    runtime = Runtime.development(
        verifiers=[judged, rule, Graded(), Opaque()],
        require=["demo.judged", "demo.rule", "demo.graded", "demo.opaque"],
    )
    return AgentApp(runtime=runtime, agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module)
    assert edges(manifest) == {
        (f"{name}.judged", "verifier:demo.judged"): "confirmed",
        (f"{name}.judged", "model_call:judge-model.score"): "confirmed",
        (f"{name}.judged", "invoke:facts.find"): "confirmed",
        (f"{name}.judged", "unresolved:calls.invoke"): "unresolved",
        (f"{name}.judged", "unresolved:calls.forget"): "unresolved",
        (f"{name}.rule", "verifier:demo.rule"): "confirmed",
        ("verifier:demo.graded", "model_call:grader.grade"): "confirmed",
    }
    nodes = {node["id"]: node for node in manifest["nodes"]}
    assert sorted(nodes) == [f"{name}.chat", f"{name}.judged", f"{name}.rule"]
    assert nodes[f"{name}.judged"]["kind"] == "verifier"
    assert nodes[f"{name}.judged"]["dimension"] == "demo.judged"
    unresolved = {d["code"] for d in manifest["diagnostics"] if d["code"].startswith("unres")}
    assert unresolved == {"unresolved_invoke", "unresolved_context_use"}
    routes = sorted(d["node_id"] for d in found(manifest, "route_unregistered"))
    assert routes == [f"{name}.judged", f"{name}.judged", "verifier:demo.graded"]


def test_a_builder_adds_each_node_once() -> None:
    builder = Builder()

    async def check(calls: Any, subject: Any, evidence: Any) -> Verdict:
        return Verdict.PASS

    decorated = verifier("demo.once", mediated=True)(check)
    spec = node_spec_of(decorated)
    assert spec is not None
    builder.add(spec, decorated)
    builder.add(spec, decorated)
    assert list(builder.graph.nodes) == [spec.node_id]
    assert builder.graph.dimensions == {"demo.once": {spec.node_id}}
    assert builder.graph.routes == {}
    builder.graph.route("x", (OperationKind.TOOL_CALL, "r", "a"), Certainty.POSSIBLE)
    assert builder.graph.edges[("x", "tool_call:r.a")] is Certainty.POSSIBLE
