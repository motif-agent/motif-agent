from typing import Any, cast

import pytest

from motif.agent import App, Module
from motif.agent.kernel.operation import MediationDenied
from motif.agent.sdk import Context, ReleaseDecision, ReleaseResult, SdkError
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.release.gate import GateMode


def development() -> App:
    return App.development(audit=None, banner=False, summary=False)


def test_a_module_tool_lives_in_the_module_namespace() -> None:
    billing = Module("billing")

    @billing.tool(name="invoices.list", key_scope="run", key="page")
    async def list_invoices(page: int) -> list[int]:
        return [page]

    @billing.tool
    async def ping() -> str:
        return "pong"

    first = node_spec_of(list_invoices)
    second = node_spec_of(ping)
    assert first is not None and first.route is not None
    assert second is not None and second.route is not None
    assert first.route[1:] == ("billing.invoices", "list")
    assert second.route[1:] == ("billing.ping", "call")

    app = development()
    app.include(billing)

    @app.agent
    async def report(ctx: Context) -> list[int]:
        await ctx.tool(ping)
        return await ctx.tool(list_invoices, 3)

    assert app.run(report) == [3]


def test_a_module_builds_no_runtime_and_opens_nothing_by_itself() -> None:
    billing = Module("billing")

    @billing.tool(name="invoices.list", key_scope="run", key="page")
    async def list_invoices(page: int) -> list[int]:
        return [page]

    app = development()

    @app.tool(name="other.thing")
    async def other() -> str:
        return "x"

    @app.agent
    async def report(ctx: Context) -> list[int]:
        return await ctx.tool(list_invoices, 1)

    with pytest.raises(MediationDenied) as denied:
        app.run(report)
    assert denied.value.reason == "unregistered_operation"


def test_a_tool_name_collision_is_refused_at_include() -> None:
    app = development()

    @app.tool(name="billing.invoices.list")
    async def direct(page: int) -> int:
        return page

    billing = Module("billing")

    @billing.tool(name="invoices.list")
    async def clash(page: int) -> int:
        return page

    with pytest.raises(SdkError, match=r"include 'billing': tool tool_call:billing.invoices.list"):
        app.include(billing)


def declare_shared(registrar: App | Module, result: int) -> None:
    async def shared(ctx: Context) -> int:
        return result

    registrar.agent(shared)


def test_a_failed_include_leaves_the_app_unchanged() -> None:
    app = development()
    declare_shared(app, 1)
    module = Module("extra")

    @module.tool(name="things.get")
    async def get() -> int:
        return 1

    declare_shared(module, 2)
    with pytest.raises(SdkError, match="agent 'shared' is already registered"):
        app.include(module)
    assert len(app.agents) == 1
    assert app._declarations.tools == []


def test_the_same_module_name_cannot_be_included_twice() -> None:
    app = development()
    app.include(Module("billing"))
    with pytest.raises(SdkError, match="module 'billing' is already included"):
        app.include(Module("billing"))
    with pytest.raises(SdkError, match="is not a Module"):
        app.include(cast(Any, object()))


@pytest.mark.parametrize("name", ["", "Billing", "bill.ing", "1billing", "bill-ing"])
def test_a_module_name_must_be_a_plain_identifier(name: str) -> None:
    with pytest.raises(SdkError, match="must be lowercase letters"):
        Module(name)


def test_checks_and_agents_of_two_modules_collide_at_include() -> None:
    first, second = Module("first"), Module("second")

    @first.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> bool:
        return True

    @second.check("answer.cited")
    def cited_too(value: Any, evidence: list[Any]) -> bool:
        return True

    app = development()
    app.include(first)
    app.include(second)
    third = Module("third")

    @third.check("answer.cited", verifier_id="cited")
    def cited_third(value: Any, evidence: list[Any]) -> bool:
        return True

    with pytest.raises(SdkError, match="check 'cited' for dimension 'answer.cited'"):
        app.include(third)


def test_module_requires_and_calls_are_defaults_for_its_agents_and_blocks() -> None:
    billing = Module("billing", requires=["answer.cited"], calls=[])

    @billing.tool(name="invoices.list", key_scope="run", key="page")
    async def list_invoices(page: int) -> list[int]:
        return [page]

    @billing.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> bool:
        return bool(evidence)

    @billing.agent
    async def inherits(ctx: Context) -> ReleaseResult:
        return await ctx.release({"a": 1}, evidence=[])

    @billing.agent(requires=["answer.extra"], calls=None)
    async def with_own(ctx: Context) -> int:
        return 1

    @billing.block
    async def helper(ctx: Context) -> int:
        return 1

    spec = node_spec_of(inherits)
    own = node_spec_of(with_own)
    block_spec = node_spec_of(helper)
    assert spec is not None and own is not None and block_spec is not None
    assert spec.requires == ("answer.cited",)
    assert own.requires == ("answer.cited", "answer.extra")
    assert spec.calls == frozenset()
    assert own.calls == frozenset()
    assert block_spec.calls == frozenset()

    app = development()
    app.include(billing)

    @app.agent
    async def outsider(ctx: Context) -> list[int]:
        return await ctx.tool(list_invoices, 1)

    assert app.run(inherits).decision is ReleaseDecision.BLOCK
    assert app.run(outsider) == [1]


def test_a_module_agent_can_declare_its_own_narrower_calls() -> None:
    billing = Module("billing", calls=[])

    @billing.tool(name="invoices.list", key_scope="run", key="page")
    async def list_invoices(page: int) -> list[int]:
        return [page]

    @billing.agent(calls=[list_invoices])
    async def allowed(ctx: Context) -> list[int]:
        return await ctx.tool(list_invoices, 1)

    @billing.agent
    async def default_scope(ctx: Context) -> list[int]:
        return await ctx.tool(list_invoices, 1)

    app = development()
    app.include(billing)
    assert app.run(allowed) == [1]
    with pytest.raises(MediationDenied):
        app.run(default_scope)


def test_include_after_the_first_run_is_refused() -> None:
    app = development()

    @app.agent
    async def early(ctx: Context) -> int:
        return 1

    app.run(early)
    with pytest.raises(SdkError, match="already built"):
        app.include(Module("late"))


def test_module_blocks_reach_the_catalog_and_agents_the_app() -> None:
    module = Module("docs")

    @module.block
    async def helper(ctx: Context) -> int:
        return 1

    @module.agent
    async def reader(ctx: Context) -> int:
        return await helper(ctx)

    app = development()
    app.include(module)
    assert app.run("reader") == 1
    assert len(app.agent_app().catalog) == 1


def test_declarations_refuse_an_agent_without_a_node_spec() -> None:
    from motif.agent.app.registry import Declarations

    def plain(ctx: Context) -> None:
        return None

    with pytest.raises(SdkError, match=r"^app/registry.py: include 'm': .* is not an @agent"):
        Declarations().add_agent(plain, "include 'm'")


def test_a_secure_runtime_is_not_built_without_signing_keys() -> None:
    from dataclasses import replace

    from motif.agent.app.build import AppParts, build_secure
    from motif.agent.app.posture import PostureRefused, development_settings

    settings = development_settings(
        audit=None,
        journal=None,
        mode=GateMode.ENFORCE,
        require=(),
        revisable=(),
        runtime_options=None,
        summary=False,
    )
    empty = AppParts(tools=[], checks=[], agents=[], blocks=[], models={}, providers=[])
    with pytest.raises(PostureRefused, match=r"^app/build.py: keys: the secure posture needs"):
        build_secure(replace(settings, keys=None), empty)
