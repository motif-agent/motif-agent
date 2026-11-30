from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from motif.viewer.schema import validate_manifest

from devtools_support import ModuleWriter, module_writer
from motif.agent.devtools import AgentApp, build_manifest


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    yield from module_writer(tmp_path, monkeypatch)


HEADER = """
from typing import Any

from motif.agent import App
from motif.agent.sdk import Context, ReleaseResult, agent

app = App.development(audit=None, banner=False)


async def answer(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": "x"}


app.model("answer-model", answer)


@app.tool(name="documents.search", key="question")
async def search_documents(question: str) -> list[str]:
    return [question]


@app.tool(name="documents.fetch", key="ident")
async def fetch_document(ident: str) -> str:
    return ident
"""


def load(modules: ModuleWriter, body: str) -> ModuleType:
    return modules.load(HEADER + body)


def manifest_of(module: ModuleType) -> dict[str, Any]:
    agent_app = module.app.agent_app()
    assert isinstance(agent_app, AgentApp)
    manifest = build_manifest(agent_app)
    validate_manifest(manifest)
    return manifest


def edges(manifest: dict[str, Any]) -> dict[tuple[str, str], str]:
    return {(e["from"], e["to"]): e["certainty"] for e in manifest["edges"]}


def codes(manifest: dict[str, Any]) -> list[str]:
    return [d["code"] for d in manifest["diagnostics"]]


RESEARCH = """
@app.block
async def draft(ctx: Context, docs: list[str]) -> dict[str, Any]:
    reply = await ctx.model("answer-model", {"docs": docs})
    return {"answer": reply["text"]}


@app.agent
async def research(ctx: Context, question: str) -> ReleaseResult:
    docs = await ctx.tool(search_documents, question)
    value = await draft(ctx, docs)
    return await ctx.release(value)
"""


def test_ctx_tool_and_ctx_model_give_a_tool_node_edges_and_no_warnings(
    modules: ModuleWriter,
) -> None:
    module = load(modules, RESEARCH)
    manifest = manifest_of(module)
    name = module.__name__
    kinds = {n["id"]: n["kind"] for n in manifest["nodes"]}
    assert kinds[f"{name}.search_documents"] == "registered"
    found = edges(manifest)
    assert found[(f"{name}.research", f"{name}.search_documents")] == "confirmed"
    assert found[(f"{name}.search_documents", "tool_call:documents.search")] == "confirmed"
    assert found[(f"{name}.draft", "model_call:answer-model.complete")] == "confirmed"
    assert found[(f"{name}.research", f"{name}.draft")] == "confirmed"
    assert not [t for _, t in found if t.startswith("unresolved:")]
    assert "unresolved_context_use" not in codes(manifest)
    assert "unresolved_tool" not in codes(manifest)
    assert "unresolved_model" not in codes(manifest)
    referenced = [
        d["node_id"] for d in manifest["diagnostics"] if d["code"] == "route_unreferenced"
    ]
    assert referenced == ["tool_call:documents.fetch"]


def test_a_tool_target_found_through_a_module_attribute_resolves(modules: ModuleWriter) -> None:
    tools = modules.load(HEADER)
    other = modules.write(
        f"""
        from {tools.__name__} import app, Context, ReleaseResult
        import {tools.__name__} as tools

        @app.agent
        async def lookup(ctx: Context, ident: str) -> ReleaseResult:
            value = await ctx.tool(tools.fetch_document, ident)
            return await ctx.release(value)
        """,
        "caller",
    )
    manifest = manifest_of(__import__(other))
    found = edges(manifest)
    assert (f"{other}.lookup", f"{tools.__name__}.fetch_document") in found
    assert "unresolved_tool" not in codes(manifest)


def test_a_closure_tool_resolves(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
def make() -> Any:
    @app.agent
    async def inner(ctx: Context, question: str) -> ReleaseResult:
        value = await ctx.tool(search_documents, question)
        return await ctx.release(value)

    return inner


made = make()
""",
    )
    manifest = manifest_of(module)
    assert "unresolved_tool" not in codes(manifest)
    assert any(t == f"{module.__name__}.search_documents" for _, t in edges(manifest))


def test_dynamic_tool_and_model_uses_still_warn(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.agent
async def dynamic(ctx: Context, name: str, which: Any) -> ReleaseResult:
    first = await ctx.tool(which, name)
    second = await ctx.model(name, {})
    return await ctx.release([first, second])
""",
    )
    manifest = manifest_of(module)
    assert sorted(codes(manifest)).count("unresolved_tool") == 1
    assert sorted(codes(manifest)).count("unresolved_model") == 1
    targets = {t for _, t in edges(manifest) if t.startswith("unresolved:")}
    assert targets == {"unresolved:ctx.tool", "unresolved:ctx.model"}


def test_a_non_tool_object_passed_to_ctx_tool_stays_unresolved(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
async def plain(question: str) -> str:
    return question


@app.agent
async def bad(ctx: Context) -> ReleaseResult:
    return await ctx.release(await ctx.tool(plain, "x"))
""",
    )
    assert "unresolved_tool" in codes(manifest_of(module))


def test_parallel_arguments_become_calls(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.agent
async def fan(ctx: Context, question: str) -> ReleaseResult:
    first, second, third = await ctx.parallel(
        ctx.tool(search_documents, question),
        ctx.model("answer-model", {}),
        lambda: ctx.tool(fetch_document, question),
    )
    return await ctx.release([first, second, third])
""",
    )
    manifest = manifest_of(module)
    name = module.__name__
    found = edges(manifest)
    assert (f"{name}.fan", f"{name}.search_documents") in found
    assert (f"{name}.fan", f"{name}.fetch_document") in found
    assert (f"{name}.fan", "model_call:answer-model.complete") in found
    assert "unresolved_parallel" not in codes(manifest)
    assert "route_unreferenced" not in codes(manifest)


def test_parallel_with_a_comprehension_expands_its_element(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.agent
async def fan(ctx: Context, ids: list[str]) -> ReleaseResult:
    found = await ctx.parallel(*[ctx.tool(fetch_document, i) for i in ids])
    return await ctx.release(found)
""",
    )
    manifest = manifest_of(module)
    assert (f"{module.__name__}.fan", f"{module.__name__}.fetch_document") in edges(manifest)
    assert "unresolved_parallel" not in codes(manifest)


def test_parallel_with_an_opaque_argument_warns(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.agent
async def fan(ctx: Context, pending: list[Any]) -> ReleaseResult:
    found = await ctx.parallel(*pending)
    return await ctx.release(found)
""",
    )
    assert "unresolved_parallel" in codes(manifest_of(module))


DELEGATION = """
from typing import Any

from motif.agent.devtools import AgentApp
from motif.agent.sdk import Context, ReleaseResult, Runtime, agent


@agent
async def worker(ctx: Context, topic: str) -> str:
    return topic


@agent(delegates_to=[worker])
async def boss(ctx: Context, topic: str) -> ReleaseResult:
    return await ctx.release(await ctx.delegate(worker, topic))


@agent
async def careless(ctx: Context, topic: str) -> ReleaseResult:
    return await ctx.release(await ctx.delegate(worker, topic))


@agent
async def caller(ctx: Context, topic: str) -> ReleaseResult:
    return await ctx.release(await worker(ctx, topic))


@agent(delegates_to=[worker])
async def dynamic(ctx: Context, target: Any) -> ReleaseResult:
    return await ctx.release(await ctx.delegate(target))


AGENTS = [worker, boss, careless, caller, dynamic]
runtime = Runtime.development(agents=AGENTS)
agent_app = AgentApp(runtime=runtime, agents=AGENTS)
"""


def test_delegate_draws_an_edge_and_checks_the_declaration(modules: ModuleWriter) -> None:
    module = modules.load(DELEGATION)
    manifest = build_manifest(module.agent_app)
    validate_manifest(manifest)
    name = module.__name__
    found = edges(manifest)
    assert found[(f"{name}.boss", f"{name}.worker")] == "confirmed"
    assert found[(f"{name}.caller", f"{name}.worker")] == "confirmed"
    assert found[(f"{name}.careless", f"{name}.worker")] == "confirmed"
    undeclared = [d for d in manifest["diagnostics"] if d["code"] == "delegation_not_declared"]
    assert [d["node_id"] for d in undeclared] == [f"{name}.careless"]
    unresolved = [d for d in manifest["diagnostics"] if d["code"] == "unresolved_delegate"]
    assert [d["node_id"] for d in unresolved] == [f"{name}.dynamic"]
    assert "unresolved:ctx.delegate" in {t for _, t in found}


def test_a_conditional_tool_call_is_possible(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.agent
async def maybe(ctx: Context, question: str, flag: bool) -> ReleaseResult:
    value = ""
    if flag:
        value = await ctx.tool(search_documents, question)
    return await ctx.release(value)
""",
    )
    manifest = manifest_of(module)
    key = (f"{module.__name__}.maybe", f"{module.__name__}.search_documents")
    assert edges(manifest)[key] == "possible"


def edge_kinds(manifest: dict[str, Any]) -> dict[tuple[str, str], list[str]]:
    return {(e["from"], e["to"]): e["kinds"] for e in manifest["edges"]}


BOTH = """
@agent(delegates_to=[worker])
async def both(ctx: Context, topic: str) -> ReleaseResult:
    first = await worker(ctx, topic)
    return await ctx.release(first + await ctx.delegate(worker, topic))


AGENTS = [both, """


def test_delegation_and_direct_call_edges_have_different_kinds(modules: ModuleWriter) -> None:
    module = modules.load(DELEGATION.replace("AGENTS = [", BOTH))
    manifest = build_manifest(module.agent_app)
    validate_manifest(manifest)
    name = module.__name__
    found = edge_kinds(manifest)
    assert found[(f"{name}.boss", f"{name}.worker")] == ["delegate"]
    assert found[(f"{name}.careless", f"{name}.worker")] == ["delegate"]
    assert found[(f"{name}.caller", f"{name}.worker")] == ["call"]
    assert found[(f"{name}.both", f"{name}.worker")] == ["call", "delegate"]
    assert found[(f"{name}.dynamic", "unresolved:ctx.delegate")] == ["delegate"]


def test_every_edge_names_its_kinds(modules: ModuleWriter) -> None:
    module = load(modules, RESEARCH)
    manifest = manifest_of(module)
    name = module.__name__
    found = edge_kinds(manifest)
    assert found[(f"{name}.research", f"{name}.draft")] == ["call"]
    assert found[(f"{name}.research", f"{name}.search_documents")] == ["tool"]
    assert found[(f"{name}.draft", "model_call:answer-model.complete")] == ["route"]
    assert all(found.values())


def test_calls_held_in_variables_reach_parallel_without_a_warning(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.block
async def child(ctx: Context, ident: str) -> str:
    return await ctx.tool(fetch_document, ident)


@app.agent
async def fan(ctx: Context, question: str) -> ReleaseResult:
    a = child(ctx, question)
    b = ctx.tool(search_documents, question)
    calls = [ctx.model("answer-model", {"n": n}) for n in range(3)]
    results = await ctx.parallel(a, b, *calls)
    return await ctx.release(results)
""",
    )
    manifest = manifest_of(module)
    name = module.__name__
    found = edges(manifest)
    assert found[(f"{name}.fan", f"{name}.child")] == "confirmed"
    assert found[(f"{name}.fan", f"{name}.search_documents")] == "confirmed"
    assert (f"{name}.fan", "model_call:answer-model.complete") in found
    assert manifest["diagnostics"] == []
    assert len(manifest["edges"]) == len(found)


def test_a_reassigned_variable_passed_to_parallel_warns(modules: ModuleWriter) -> None:
    module = load(
        modules,
        """
@app.agent
async def fan(ctx: Context, question: str, flag: bool) -> ReleaseResult:
    pending = ctx.tool(search_documents, question)
    if flag:
        pending = ctx.tool(fetch_document, question)
    results = await ctx.parallel(pending)
    return await ctx.release(results)
""",
    )
    manifest = manifest_of(module)
    warnings = [d for d in manifest["diagnostics"] if d["code"] == "unresolved_parallel"]
    assert len(warnings) == 1
    assert "parallel argument 'pending' is not assigned exactly once" in warnings[0]["message"]
    assert edge_kinds(manifest)[(f"{module.__name__}.fan", "unresolved:ctx.parallel")] == ["call"]
