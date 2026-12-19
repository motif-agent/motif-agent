import textwrap
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tystio.agent.ext.analysis.analyzer import AnalysisStatus, check
from tystio.agent.ext.analysis.facts import FactKind, facts_from_source, facts_of
from tystio.agent.kernel.operation import OperationKind, Route
from tystio.agent.sdk import MODEL_ACTION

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
        from tystio.agent import App
        from tystio.agent.sdk import Context, agent

        app = App.development(audit=None, banner=False)

        @app.tool(name="crm.lookup", key_scope="run", key="ident")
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


VARIABLES = """
        @agent
        async def child_a(ctx, n):
            await ctx.model("a", n)

        @agent
        async def child_b(ctx, n):
            await ctx.model("b", n)
"""


def test_calls_held_in_variables_run_when_parallel_receives_them() -> None:
    result = source_facts(
        VARIABLES
        + """
        async def agent(ctx):
            a = child_a(ctx, 1)
            b = ctx.model("m", {})
            calls = [child_b(ctx, i) for i in range(3)]
            pair = (ctx.model("p", 1), lambda: ctx.model("q", 2))
            thunk = lambda: ctx.model("t", 3)
            return await ctx.parallel(a, b, *calls, *pair, thunk)
        """
    )
    rows = [(f.kind, f.resource, f.via, f.awaited, f.unresolved_reason) for f in result.facts]
    assert sorted(rows, key=str) == sorted(
        [
            (FactKind.AGENT_CALL, None, (), True, None),
            (FactKind.MODEL, "a", ("child_a",), True, None),
            (FactKind.MODEL, "m", (), True, None),
            (FactKind.AGENT_CALL, None, (), True, None),
            (FactKind.MODEL, "b", ("child_b",), True, None),
            (FactKind.MODEL, "p", (), True, None),
            (FactKind.MODEL, "q", (), True, None),
            (FactKind.MODEL, "t", (), True, None),
            (FactKind.PARALLEL, None, (), True, None),
        ],
        key=str,
    )
    routes = [(OperationKind.MODEL_CALL, name, MODEL_ACTION) for name in "abmpqt"]
    report = check(result, Config(registered_routes=routes), requires_release=False)
    assert report.with_status(AnalysisStatus.VIOLATION) == ()
    assert report.with_status(AnalysisStatus.UNRESOLVED) == ()


def test_a_list_of_variables_is_followed_into_parallel() -> None:
    result = source_facts(
        """
        async def agent(ctx):
            first = ctx.model("a", 1)
            second = ctx.model("b", 2)
            both = [first, second]
            if ctx:
                return await ctx.parallel(*both)
        """
    )
    assert [(f.kind, f.awaited) for f in result.facts if f.kind is FactKind.MODEL] == [
        (FactKind.MODEL, True),
        (FactKind.MODEL, True),
    ]
    assert [f.unresolved_reason for f in result.facts if f.kind is FactKind.PARALLEL] == [None]


def test_a_variable_that_is_awaited_directly_is_one_executed_call() -> None:
    result = source_facts(
        """
        async def agent(ctx):
            pending = ctx.model("m", {})
            return await pending
        """
    )
    assert [(f.kind, f.resource, f.awaited) for f in result.facts] == [(FactKind.MODEL, "m", True)]


@pytest.mark.parametrize(
    ("body", "name"),
    [
        (
            """
            a = ctx.model("m", 1)
            a = ctx.model("m", 2)
            await ctx.parallel(a)
            """,
            "a",
        ),
        (
            """
            if flag:
                a = ctx.model("m", 1)
            await ctx.parallel(a)
            """,
            "a",
        ),
        (
            """
            a = ctx.model("m", 1)
            await ctx.parallel(a)
            await a
            """,
            "a",
        ),
        (
            """
            calls = [ctx.model("m", 1)]
            calls.append(ctx.model("m", 2))
            await ctx.parallel(*calls)
            """,
            "calls",
        ),
        (
            """
            await ctx.parallel(a)
            a = ctx.model("m", 1)
            """,
            "a",
        ),
        (
            """
            for a in flag:
                pass
            await ctx.parallel(a)
            """,
            "a",
        ),
    ],
)
def test_a_variable_that_cannot_be_determined_makes_parallel_unresolved(
    body: str, name: str
) -> None:
    source = "async def agent(ctx, flag):\n" + textwrap.indent(textwrap.dedent(body), "    ")
    result = facts_from_source(source, FILE, "agent")
    parallel = [f for f in result.facts if f.kind is FactKind.PARALLEL]
    assert [f.unresolved_reason for f in parallel] == [
        f"parallel argument '{name}' is not assigned exactly once before its only use, "
        "so what it runs cannot be determined"
    ]
    assert not any(f.awaited for f in result.facts if f.kind is FactKind.MODEL)
    report = check(result, Config(), requires_release=False)
    assert "unresolved_parallel" in [f.code for f in report.with_status(AnalysisStatus.UNRESOLVED)]


def test_a_variable_holding_something_else_makes_parallel_unresolved() -> None:
    result = source_facts(
        """
        async def agent(ctx, flag):
            count = 3
            await ctx.parallel(count)
            single = ctx.model("m", 1)
            await ctx.parallel(*single)
        """
    )
    reasons = [f.unresolved_reason for f in result.facts if f.kind is FactKind.PARALLEL]
    tail = "holds a value that is not a call, a lambda, a list or tuple literal or a comprehension"
    assert reasons == [f"parallel argument 'count' {tail}", f"parallel argument 'single' {tail}"]


def test_parameters_and_module_names_passed_to_parallel_keep_their_old_meaning() -> None:
    result = source_facts(
        """
        async def agent(ctx, thunk):
            await ctx.parallel(thunk, helper, module.helper)
        """
    )
    assert [(f.kind, f.unresolved_reason) for f in result.facts] == [(FactKind.PARALLEL, None)]


def test_a_direct_agent_call_and_a_delegation_are_different_facts() -> None:
    result = source_facts(
        """
        @agent
        async def worker(ctx):
            return 1

        @block
        async def step(ctx):
            return 1

        async def agent(ctx):
            await worker(ctx)
            await ctx.delegate(worker)
            await step(ctx)
            worker(ctx)
        """
    )
    assert [(f.kind, f.target, f.awaited) for f in result.facts] == [
        (FactKind.AGENT_CALL, ("worker",), True),
        (FactKind.DELEGATE, ("worker",), True),
        (FactKind.AGENT_CALL, ("worker",), False),
    ]
    report = check(result, Config(), requires_release=False)
    assert [f.code for f in report.with_status(AnalysisStatus.VIOLATION)] == ["not_awaited"]


def test_an_imported_agent_called_directly_is_an_agent_call_fact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = load(
        tmp_path,
        monkeypatch,
        """
        from tystio.agent.sdk import Context, agent

        @agent
        async def worker(ctx: Context) -> str:
            return "x"
        """,
    )
    module = load(
        tmp_path,
        monkeypatch,
        f"""
        from {library.__name__} import worker
        from tystio.agent.sdk import Context, agent

        @agent
        async def boss(ctx: Context) -> str:
            return await worker(ctx)
        """,
    )
    kinds = [(f.kind, f.target) for f in facts_of(module.boss).facts]
    assert (FactKind.AGENT_CALL, ("worker",)) in kinds
    assert FactKind.DELEGATE not in [kind for kind, _ in kinds]
