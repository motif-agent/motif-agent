import importlib.util
import sys
import textwrap
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tystio.agent.ext.analysis.analyzer import (
    ANALYSIS_ASSUMPTIONS,
    AnalysisReport,
    AnalysisStatus,
    Finding,
    check,
)
from tystio.agent.ext.analysis.calls import call_graph_facts, call_sites_from_source
from tystio.agent.ext.analysis.facts import (
    AgentFacts,
    AnalysisError,
    CallFact,
    Certainty,
    FactKind,
    SourceLocation,
    facts_from_source,
    facts_of,
)
from tystio.agent.kernel.operation import OperationKind, Route

FILE = "agent.py"


class Registry:
    def __init__(self, known: Iterable[str]) -> None:
        self.known = frozenset(known)

    def require_known(self, dimension_ids: Iterable[str]) -> None:
        unknown = set(dimension_ids) - self.known
        if unknown:
            raise KeyError(sorted(unknown))


@dataclass
class Config:
    verifier_dimensions: Collection[str] = ()
    required_dimensions: Collection[str] = ()
    registered_routes: Collection[Route] = ()
    registry: Registry = field(default_factory=lambda: Registry(()))


def facts(source: str, name: str = "agent") -> AgentFacts:
    return facts_from_source(textwrap.dedent(source), FILE, name)


def summary(agent_facts: AgentFacts) -> list[tuple[Any, ...]]:
    return [
        (
            fact.kind.value,
            fact.location.line,
            fact.dimension,
            fact.route,
            fact.unresolved_reason,
            fact.via,
            fact.awaited,
        )
        for fact in agent_facts.facts
    ]


def codes(report: AnalysisReport) -> list[tuple[str, str]]:
    return [(finding.status.value, finding.code) for finding in report.findings]


def test_understood_calls_and_constant_resolution() -> None:
    result = facts(
        """
        from tystio.agent.kernel.operation import MODEL_ACTION as COMPLETE, OperationKind
        from other.lib import MODEL_ACTION as FOREIGN
        DIM: str = "tone"
        RESOURCE = "crm"
        COUNT = 3

        async def agent(ctx, value):
            await ctx.verify(DIM, value)
            await ctx.invoke(OperationKind.MODEL_CALL, "llm", COMPLETE)
            await ctx.call(resource=RESOURCE, action="lookup")
            ctx.read("x")
            ctx.annotate("note")
            print(ctx.run_id)
            await ctx.release(value)
        """
    )
    assert result.agent_name == "agent"
    assert result.location == SourceLocation(FILE, 8)
    assert summary(result) == [
        ("verify", 9, "tone", None, None, (), True),
        ("invoke", 10, None, (OperationKind.MODEL_CALL, "llm", "complete"), None, (), True),
        ("call", 11, None, (OperationKind.TOOL_CALL, "crm", "lookup"), None, (), True),
        ("release", 15, None, None, None, (), True),
    ]


def test_unresolvable_arguments_and_unknown_uses_are_recorded() -> None:
    result = facts(
        """
        import enum
        async def agent(ctx, value, dim, **kw):
            await ctx.verify(dim)
            await ctx.invoke(Other.MODEL_CALL, "r", "a")
            await ctx.invoke(enum.OperationKind.NOPE, "r", "a")
            await ctx.invoke(kind=OperationKind.INVOKE, resource="r")
            await ctx.call("r", **kw)
            await ctx.teleport()
            store(ctx)
            ctx.run_id = 1
        """
    )
    rows = summary(result)
    assert rows[0][:5] == ("verify", 4, None, None, "verify dimension is not a string literal")
    invoke_reason = "invoke kind, resource and action are not all literals"
    assert [row[4] for row in rows[1:4]] == [invoke_reason] * 3
    assert rows[4][4] == "call resource and action are not both string literals"
    assert rows[5][:2] == ("context_use", 9)
    assert rows[5][4] == "context method 'teleport' is not understood"
    stray = "context is used in a way the analyzer does not follow"
    assert [(row[0], row[1], row[4]) for row in rows[6:]] == [
        ("context_use", 10, stray),
        ("context_use", 11, stray),
    ]


def test_unawaited_calls_are_marked_not_awaited() -> None:
    result = facts(
        """
        async def agent(ctx):
            ctx.verify("tone")
            pending = ctx.release(1)
            await pending
        """
    )
    assert [(f.kind, f.awaited) for f in result.facts] == [
        (FactKind.VERIFY, False),
        (FactKind.RELEASE, True),
    ]


def test_helpers_are_followed_one_level_and_tools_become_calls() -> None:
    result = facts(
        """
        @tools.register("crm", "update")
        async def update_crm(ctx, record):
            return record

        @agent
        async def other_agent(ctx):
            await ctx.release(1)

        def sync_helper(c):
            c.verify("sync")

        async def checker(a, c):
            await c.verify("tone")
            await deeper(c)

        async def deeper(c):
            await c.release(1)

        async def agent(ctx):
            await checker(None, ctx)
            await checker(c=ctx, a=None)
            checker(None, ctx)
            sync_helper(ctx)
            await update_crm(ctx, {})
            update_crm(None, ctx)
            await other_agent(ctx)
            unknown_helper(ctx)
        """
    )
    rows = summary(result)
    depth_reason = "helper 'deeper' is deeper than the followed depth 1"
    assert ("verify", 14, "tone", None, None, ("checker",), True) in rows
    assert ("context_use", 15, None, None, depth_reason, ("checker",), True) in rows
    assert ("verify", 14, "tone", None, None, ("checker",), False) in rows
    assert ("context_use", 15, None, None, depth_reason, ("checker",), False) in rows
    assert ("verify", 11, "sync", None, None, ("sync_helper",), False) in rows
    tool_route = (OperationKind.TOOL_CALL, "crm", "update")
    assert ("call", 25, None, tool_route, None, (), True) in rows
    stray = "context is used in a way the analyzer does not follow"
    stray_lines = sorted(row[1] for row in rows if row[4] == stray)
    assert stray_lines == [26, 28]
    assert ("release", 8, None, None, None, ("other_agent",), True) in rows
    assert [row[1] for row in rows] == sorted(row[1] for row in rows)


@pytest.mark.parametrize(
    ("helper", "call", "through"),
    [
        ("async def helper(*args):\n    await args[0].call('evil', 'x')", "helper(ctx)", "*args"),
        ("async def helper(a, *rest):\n    pass", "helper(None, ctx)", "*args"),
        (
            "async def helper(**kw):\n    await kw['c'].call('evil', 'x')",
            "helper(c=ctx)",
            "**kwargs",
        ),
        ("async def helper(c, /, **kw):\n    pass", "helper(None, c=ctx)", "**kwargs"),
    ],
)
def test_a_context_passed_to_helper_varargs_is_unresolved(
    helper: str, call: str, through: str
) -> None:
    source = f"{helper}\n\nasync def agent(ctx):\n    await {call}\n    await ctx.release(1)\n"
    agent_facts = facts_from_source(source, FILE, "agent")
    reason = f"helper 'helper' receives the context through {through}"
    assert [fact.unresolved_reason for fact in agent_facts.facts] == [reason, None]
    report = check(agent_facts, Config())
    assert report.overall() is AnalysisStatus.UNRESOLVED
    assert ("unresolved", "unresolved_context_use") in codes(report)


def test_missing_agent_or_context_parameter_is_an_error() -> None:
    with pytest.raises(AnalysisError, match="agent function 'agent' not found"):
        facts("def other(ctx): pass\n")
    with pytest.raises(AnalysisError, match="agent 'agent' has no context parameter"):
        facts("async def agent(): pass\n")


def load_module(tmp_path: Path, name: str, source: str) -> ModuleType:
    path = tmp_path / f"{name}.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[name]
    return module


def test_facts_of_reads_the_source_of_a_decorated_function(tmp_path: Path) -> None:
    module = load_module(
        tmp_path,
        "sample_agent_mod",
        """
        import functools

        def wrap(fn):
            @functools.wraps(fn)
            async def inner(*a):
                return await fn(*a)
            return inner

        @wrap
        async def my_agent(ctx):
            await ctx.verify("tone")
            await ctx.release(1)
        """,
    )
    result = facts_of(module.my_agent)
    assert result.agent_name == "my_agent"
    assert result.location.file == str(tmp_path / "sample_agent_mod.py")
    assert [f.kind for f in result.facts] == [FactKind.VERIFY, FactKind.RELEASE]
    with pytest.raises(AnalysisError, match="len: source file is not available"):
        facts_of(len)


def test_facts_of_analyses_the_definition_that_runs_when_a_name_is_redefined(
    tmp_path: Path,
) -> None:
    source = """
        import functools

        def wrap(fn):
            @functools.wraps(fn)
            async def inner(*a):
                return await fn(*a)
            return inner

        async def my_agent(ctx):
            await ctx.verify("tone")
            await ctx.release(1)

        @wrap
        async def my_agent(ctx):
            await ctx.verify("tone")
        """
    module = load_module(tmp_path, "redefined_agent_mod", source)
    result = facts_of(module.my_agent)
    assert [f.kind for f in result.facts] == [FactKind.VERIFY]
    assert result.location.line == 15
    report = check(result, Config(verifier_dimensions=("tone",), registry=Registry(("tone",))))
    assert report.overall() is AnalysisStatus.VIOLATION
    with pytest.raises(AnalysisError, match="'my_agent' is defined 2 times"):
        facts(source, "my_agent")


def test_facts_of_finds_an_agent_defined_inside_an_app_factory(tmp_path: Path) -> None:
    module = load_module(
        tmp_path,
        "factory_agent_mod",
        """
        def agent_app():
            async def answer(ctx, text):
                await ctx.verify("answer.present")
                return await ctx.release({"answer": text})

            return answer
        """,
    )
    result = facts_of(module.agent_app())
    assert [f.kind for f in result.facts] == [FactKind.VERIFY, FactKind.RELEASE]
    assert result.location.line == 3


def test_facts_of_refuses_an_agent_whose_definition_is_not_in_the_source(
    tmp_path: Path,
) -> None:
    module = load_module(
        tmp_path,
        "edited_agent_mod",
        """
        async def my_agent(ctx):
            await ctx.release(1)
        """,
    )
    (tmp_path / "edited_agent_mod.py").write_text(
        "\n\nasync def my_agent(ctx):\n    await ctx.release(1)\n", encoding="utf-8"
    )
    with pytest.raises(AnalysisError, match="agent function 'my_agent' not found"):
        facts_of(module.my_agent)


def test_call_sites_record_certainty_awaiting_and_facts() -> None:
    source = textwrap.dedent(
        """
        class Agent:
            async def run(self, ctx, flag):
                await ctx.verify("tone")
                helper(flag.value, key=ctx.run_id)
                if flag:
                    await ctx.call("crm", "read")
                    return None
                ctx.read("x")
                obj.method()
                await ctx.invoke(kind, "r", "a")
                (lambda: 1)()
        """
    )
    sites = call_sites_from_source(source, FILE, "run")
    rows = [(s.expression, s.name, s.awaited, s.conditional, s.certainty) for s in sites]
    assert rows == [
        ("ctx.verify", None, True, False, Certainty.CONFIRMED),
        ("helper", "helper", False, False, Certainty.CONFIRMED),
        ("ctx.call", None, True, True, Certainty.POSSIBLE),
        ("obj.method", None, False, True, Certainty.UNRESOLVED),
        ("ctx.invoke", None, True, True, Certainty.UNRESOLVED),
        ("lambda: 1", None, False, True, Certainty.UNRESOLVED),
    ]
    assert sites[0].fact is not None and sites[0].fact.dimension == "tone"
    assert sites[1].argument_paths == (("flag", "value"), ("ctx", "run_id"))
    assert sites[1].dotted_path == ("helper",)
    assert sites[2].location == SourceLocation(FILE, 7)
    assert sites[2].fact is not None
    assert sites[2].fact.route == (OperationKind.TOOL_CALL, "crm", "read")


def test_call_sites_for_verification_calls_and_static_methods() -> None:
    source = textwrap.dedent(
        """
        DIM = "kb"
        class V:
            @staticmethod
            async def verify(calls, subject):
                await calls.invoke("llm", "complete", subject)
                await calls.lookup(DIM, action="search", value=subject)
                await calls.invoke(subject, "complete")
                await calls.other()

        def no_params():
            go()
        """
    )
    sites = call_sites_from_source(source, FILE, "verify", verification_calls=True)
    facts_found = [s.fact for s in sites]
    assert all(f is not None for f in facts_found)
    assert [f.route for f in facts_found if f is not None] == [
        (OperationKind.MODEL_CALL, "llm", "complete"),
        (OperationKind.INVOKE, "kb", "search"),
        None,
        None,
    ]
    assert [s.certainty for s in sites] == [
        Certainty.CONFIRMED,
        Certainty.CONFIRMED,
        Certainty.UNRESOLVED,
        Certainty.UNRESOLVED,
    ]
    last = facts_found[3]
    assert last is not None
    assert last.unresolved_reason == "verification calls method 'other' is not understood"
    plain = call_sites_from_source(source, FILE, "no_params")
    assert [(s.name, s.fact) for s in plain] == [("go", None)]
    with pytest.raises(AnalysisError, match="function 'missing' not found"):
        call_sites_from_source(source, FILE, "missing")


def test_call_graph_facts_uses_first_line_to_pick_the_function(tmp_path: Path) -> None:
    module = load_module(
        tmp_path,
        "sample_graph_mod",
        """
        if True:
            async def step(ctx):
                await ctx.verify("first")
        else:
            async def step(ctx):
                await ctx.verify("second")

        async def step2(ctx):
            ctx.verify("x")
        """,
    )
    sites = call_graph_facts(module.step)
    assert [s.fact.dimension for s in sites if s.fact is not None] == ["first"]
    assert [s.awaited for s in call_graph_facts(module.step2)] == [False]
    with pytest.raises(AnalysisError, match="source file is not available"):
        call_graph_facts(len)


def test_report_for_a_well_formed_agent_is_proven() -> None:
    agent_facts = facts(
        """
        async def agent(ctx):
            await ctx.verify("tone")
            await ctx.call("crm", "read")
            await ctx.release(1)
        """
    )
    config = Config(
        verifier_dimensions={"tone"},
        required_dimensions={"tone"},
        registered_routes={(OperationKind.TOOL_CALL, "crm", "read")},
        registry=Registry({"tone"}),
    )
    report = check(agent_facts, config)
    assert codes(report) == [
        ("proven", "verify_registered"),
        ("proven", "route_registered"),
        ("proven", "release_present"),
        ("proven", "required_dimension_verified"),
    ]
    assert report.overall() is AnalysisStatus.PROVEN
    assert report.assumptions == ANALYSIS_ASSUMPTIONS
    rendered = report.render()
    assert rendered.splitlines()[0] == (
        "proven: agent.py:3: verify_registered: dimension 'tone' has a registered verifier"
    )
    assert "proven holds only under these assumptions:" in rendered
    assert rendered.endswith("agent: overall: proven")
    assert "verify, invoke, call and release" in ANALYSIS_ASSUMPTIONS[1]


def test_report_flags_violations_in_severity_order() -> None:
    agent_facts = facts(
        """
        async def agent(ctx):
            await ctx.verify("tone")
            await ctx.verify("facts")
            await ctx.invoke(OperationKind.MODEL_CALL, "llm", "complete")
            ctx.call("crm", "read")
            ctx.annotate("x")
        """
    )
    config = Config(
        verifier_dimensions={"facts", "pii"},
        required_dimensions={"pii", "legal"},
        registry=Registry(()),
    )
    report = check(agent_facts, config)
    assert codes(report) == [
        ("violation", "verifier_missing"),
        ("violation", "dimension_unregistered"),
        ("violation", "route_unregistered"),
        ("violation", "not_awaited"),
        ("violation", "release_missing"),
        ("violation", "required_dimension_without_verifier"),
        ("violation", "required_dimension_unenforced"),
    ]
    messages = [f.message for f in report.findings]
    assert messages[2] == "route 'model_call/llm/complete' is not registered and would be denied"
    assert messages[3] == "call call is not awaited, so it never runs"
    assert report.overall() is AnalysisStatus.VIOLATION
    assert len(report.with_status(AnalysisStatus.VIOLATION)) == 7
    assert report.with_status(AnalysisStatus.PROVEN) == ()


def test_unresolved_and_deferred_statuses() -> None:
    unresolved = facts(
        """
        async def agent(ctx, dim):
            await ctx.verify(dim)
            stash(ctx)
        """
    )
    report = check(unresolved, Config())
    assert codes(report) == [
        ("unresolved", "unresolved_verify"),
        ("unresolved", "unresolved_context_use"),
        ("unresolved", "release_unresolved"),
    ]
    assert report.overall() is AnalysisStatus.UNRESOLVED

    deferred = facts(
        """
        async def agent(ctx):
            await ctx.release(1)
        """
    )
    report = check(deferred, Config(verifier_dimensions={"pii"}, required_dimensions={"pii"}))
    assert codes(report) == [
        ("proven", "release_present"),
        ("deferred", "required_dimension_deferred"),
    ]
    assert report.overall() is AnalysisStatus.DEFERRED

    no_release = check(facts("async def agent(ctx):\n    pass\n"), Config(), requires_release=False)
    assert codes(no_release) == [("proven", "release_not_required")]
    assert (
        no_release.findings[0].message == "agent 'agent' is checked without a release requirement"
    )


def test_an_empty_report_is_unresolved() -> None:
    finding = Finding(AnalysisStatus.PROVEN, "c", SourceLocation("f.py", 3), "m")
    assert finding.render() == "f.py:3: c: m"
    empty = AnalysisReport("a", (), ())
    assert empty.overall() is AnalysisStatus.UNRESOLVED
    assert empty.render().splitlines() == [
        "proven holds only under these assumptions:",
        "a: overall: unresolved",
    ]
    fact = CallFact(FactKind.INVOKE, SourceLocation("f.py", 1), resource="r")
    assert fact.route is None


@pytest.mark.parametrize(
    "source",
    [
        """
        RESOURCE = "crm"
        ACTION = "read"
        DIMENSION = "grounded"

        async def agent(ctx, request):
            RESOURCE = request["resource"]
            ACTION = request["action"]
            DIMENSION = request["dimension"]
            value = await ctx.call(RESOURCE, ACTION, {})
            await ctx.verify(DIMENSION, value)
            await ctx.release(value)
        """,
        """
        ACTION = "read"
        DIMENSION = "grounded"

        async def agent(ctx, RESOURCE, DIMENSION):
            value = await ctx.call(RESOURCE, ACTION, {})
            await ctx.verify(DIMENSION, value)
            await ctx.release(value)
        """,
        """
        import os

        RESOURCE = "crm"
        RESOURCE = os.environ["TARGET"]
        DIMENSION = "grounded"
        DIMENSION += os.environ["SUFFIX"]

        async def agent(ctx):
            value = await ctx.call(RESOURCE, "read", {})
            await ctx.verify(DIMENSION, value)
            await ctx.release(value)
        """,
        """
        RESOURCE = "crm"
        DIMENSION = "grounded"

        def rebind():
            global RESOURCE, DIMENSION
            RESOURCE, DIMENSION = "payments", "none"

        async def agent(ctx):
            value = await ctx.call(RESOURCE, "read", {})
            await ctx.verify(DIMENSION, value)
            await ctx.release(value)
        """,
    ],
    ids=["local", "parameter", "module-rebind", "global-rebind"],
)
def test_a_constant_name_that_is_bound_again_is_not_resolved(source: str) -> None:
    config = Config(
        verifier_dimensions=("grounded",),
        required_dimensions=("grounded",),
        registered_routes={(OperationKind.TOOL_CALL, "crm", "read")},
        registry=Registry({"grounded"}),
    )
    report = check(facts(source), config)
    assert report.overall() is AnalysisStatus.UNRESOLVED
    assert ("unresolved", "unresolved_call") in codes(report)
    assert ("unresolved", "unresolved_verify") in codes(report)
    assert ("proven", "route_registered") not in codes(report)
    assert ("proven", "verify_registered") not in codes(report)


def test_parallel_on_anything_but_the_context_does_not_count_as_running_its_arguments() -> None:
    foreign = facts(
        """
        class Sink:
            def parallel(self, *coroutines):
                for coroutine in coroutines:
                    coroutine.close()

        sink = Sink()

        async def agent(ctx, value):
            pending = ctx.release(value)
            sink.parallel(ctx.release(value), lambda: ctx.release(value), pending)
            return value
        """
    )
    assert [(fact.kind.value, fact.awaited) for fact in foreign.facts] == [
        ("release", False),
        ("release", False),
        ("release", False),
    ]
    report = check(foreign, Config())
    assert report.overall() is AnalysisStatus.VIOLATION
    assert ("proven", "release_present") not in codes(report)
    assert ("violation", "release_missing") in codes(report)
    own = facts(
        """
        async def helper(c, value):
            await c.parallel(c.release(value))

        async def agent(ctx, value):
            await ctx.parallel(helper(ctx, value), lambda: ctx.verify("tone", value))
        """
    )
    assert [(fact.kind.value, fact.via, fact.awaited) for fact in own.facts] == [
        ("parallel", ("helper",), True),
        ("release", ("helper",), True),
        ("parallel", (), True),
        ("verify", (), True),
    ]


def test_call_sites_do_not_count_a_foreign_parallel_argument_as_awaited() -> None:
    sites = call_sites_from_source(
        textwrap.dedent(
            """
            async def agent(ctx, sink, value):
                sink.parallel(ctx.release(value))
                await ctx.parallel(ctx.release(value))
            """
        ),
        FILE,
        "agent",
    )
    assert [(site.expression, site.awaited) for site in sites] == [
        ("sink.parallel", False),
        ("ctx.release", False),
        ("ctx.parallel", True),
        ("ctx.release", True),
    ]
