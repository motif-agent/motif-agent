import textwrap
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from motif.agent.core.kernel import OperationKind, Route
from motif.agent.ext.analyzer import AnalysisStatus, check
from motif.agent.ext.analyzer_facts import FactKind, facts_from_source, facts_of
from motif.agent.sdk import MODEL_ACTION

FILE = "agent.py"


class Registry:
    def require_known(self, dimension_ids: Iterable[str]) -> None:
        return None


@dataclass
class Config:
    verifier_dimensions: Collection[str] = ()
    required_dimensions: Collection[str] = ()
    registered_routes: Collection[Route] = ()
    registry: Registry = field(default_factory=Registry)


def source_facts(source: str) -> Any:
    return facts_from_source(textwrap.dedent(source), FILE, "agent")


def test_ctx_model_with_a_literal_name_is_a_model_call_fact() -> None:
    result = source_facts(
        """
        NAME = "chat"
        async def agent(ctx):
            await ctx.model("chat-model", {})
            await ctx.model(NAME, {})
            await ctx.model(name="kw", value={})
        """
    )
    assert [(f.kind, f.route) for f in result.facts] == [
        (FactKind.MODEL, (OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION)),
        (FactKind.MODEL, (OperationKind.MODEL_CALL, "chat", MODEL_ACTION)),
        (FactKind.MODEL, (OperationKind.MODEL_CALL, "kw", MODEL_ACTION)),
    ]


def test_ctx_model_with_a_dynamic_name_is_unresolved() -> None:
    result = source_facts(
        """
        async def agent(ctx, name):
            await ctx.model(name, {})
        """
    )
    assert result.facts[0].unresolved_reason == "model name is not a string literal"


def test_a_model_call_that_is_not_awaited_is_a_violation() -> None:
    result = source_facts(
        """
        async def agent(ctx):
            ctx.model("m", {})
        """
    )
    route = (OperationKind.MODEL_CALL, "m", MODEL_ACTION)
    report = check(result, Config(registered_routes=[route]), requires_release=False)
    assert report.with_status(AnalysisStatus.VIOLATION)[0].code == "not_awaited"
    awaited = source_facts(
        """
        async def agent(ctx):
            await ctx.model("m", {})
        """
    )
    ok = check(awaited, Config(registered_routes=[route]), requires_release=False)
    assert [f.code for f in ok.with_status(AnalysisStatus.PROVEN)][:1] == ["route_registered"]
    missing = check(awaited, Config(), requires_release=False)
    assert missing.with_status(AnalysisStatus.VIOLATION)[0].code == "route_unregistered"


def test_a_tool_target_cannot_be_resolved_from_source_alone() -> None:
    result = source_facts(
        """
        async def agent(ctx):
            await ctx.tool(search, "q")
        """
    )
    fact = result.facts[0]
    assert fact.kind is FactKind.TOOL
    assert fact.unresolved_reason is not None
    assert fact.target == ("search",)


def test_parallel_arguments_are_executed_calls() -> None:
    result = source_facts(
        """
        async def agent(ctx, items):
            await ctx.parallel(
                ctx.model("a", {}),
                lambda: ctx.model("b", {}),
                *[ctx.model("c", i) for i in items],
                helper,
            )
        """
    )
    kinds = [(f.kind, f.resource, f.awaited) for f in result.facts]
    assert kinds == [
        (FactKind.PARALLEL, None, True),
        (FactKind.MODEL, "a", True),
        (FactKind.MODEL, "b", True),
        (FactKind.MODEL, "c", True),
    ]


def test_parallel_that_is_not_awaited_is_a_violation_once() -> None:
    result = source_facts(
        """
        async def agent(ctx):
            ctx.parallel(ctx.model("a", {}))
        """
    )
    route = (OperationKind.MODEL_CALL, "a", MODEL_ACTION)
    report = check(result, Config(registered_routes=[route]), requires_release=False)
    violations = report.with_status(AnalysisStatus.VIOLATION)
    assert [f.code for f in violations] == ["not_awaited"]


def test_parallel_with_unsupported_arguments_is_unresolved() -> None:
    starred = source_facts(
        """
        async def agent(ctx, pending):
            await ctx.parallel(*pending)
        """
    )
    keyword = source_facts(
        """
        async def agent(ctx):
            await ctx.parallel(limit=2)
        """
    )
    computed = source_facts(
        """
        async def agent(ctx):
            await ctx.parallel([1][0])
        """
    )
    assert starred.facts[0].unresolved_reason is not None
    assert keyword.facts[0].unresolved_reason == "parallel does not take keyword arguments"
    assert computed.facts[0].unresolved_reason is not None


def test_delegate_without_a_resolvable_agent_is_unresolved() -> None:
    result = source_facts(
        """
        async def agent(ctx):
            await ctx.delegate(worker)
            await ctx.delegate(pick())
        """
    )
    assert [f.kind for f in result.facts] == [FactKind.DELEGATE, FactKind.DELEGATE]
    assert all(f.unresolved_reason is not None for f in result.facts)


def test_release_with_evidence_is_still_understood() -> None:
    result = source_facts(
        """
        async def agent(ctx, value):
            await ctx.release(value, evidence=value)
        """
    )
    assert [(f.kind, f.unresolved_reason) for f in result.facts] == [(FactKind.RELEASE, None)]


def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str) -> ModuleType:
    import importlib

    monkeypatch.syspath_prepend(str(tmp_path))
    name = f"declared_facts_{abs(hash(source))}"
    (tmp_path / f"{name}.py").write_text(textwrap.dedent(source), encoding="utf-8")
    importlib.invalidate_caches()
    return importlib.import_module(name)


def test_facts_of_resolves_tools_and_delegates_through_the_namespace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load(
        tmp_path,
        monkeypatch,
        """
        from motif.agent import App
        from motif.agent.sdk import Context, agent

        app = App.development(audit=None, banner=False)

        @app.tool(name="crm.lookup", key="ident")
        async def lookup(ident: str) -> str:
            return ident

        @agent
        async def worker(ctx: Context) -> str:
            return "x"

        @agent(delegates_to=[worker])
        async def boss(ctx: Context) -> str:
            first = await ctx.tool(lookup, "a")
            second = await ctx.delegate(worker)
            return first + second
        """,
    )
    result = facts_of(module.boss)
    tool, delegate = result.facts
    assert tool.kind is FactKind.TOOL
    assert tool.route == (OperationKind.TOOL_CALL, "crm", "lookup")
    assert tool.target == ("lookup",)
    assert delegate.kind is FactKind.DELEGATE
    assert delegate.unresolved_reason is None
    assert delegate.target == ("worker",)
