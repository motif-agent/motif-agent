from typing import Any, cast

import pytest

from multi_agent_support import Recorded, node_id
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.sdk import AssuranceRegistry, Context, Runtime, SdkError, SecurityConfig, agent
from tystio.agent.sdk.execution.limits import RuntimeLimits
from tystio.agent.sdk.execution.runtime import services_of


@agent
async def leaf(ctx: Context) -> str:
    return "leaf"


@agent
async def other(ctx: Context) -> str:
    return "other"


@agent(calls_agents=[leaf])
async def declaring(ctx: Context, target: str) -> str:
    if target == "leaf":
        return await leaf(ctx)
    return await other(ctx)


@agent(calls_agents=[f"{__name__}.leaf"])
async def declaring_by_id(ctx: Context) -> str:
    return await leaf(ctx)


@agent(calls_agents=[])
async def declaring_nothing(ctx: Context) -> str:
    return await leaf(ctx)


@agent
async def undeclared(ctx: Context) -> str:
    return await leaf(ctx) + await other(ctx)


def local(agents: list[Any], depth: int, **options: Any) -> Runtime:
    return Runtime.local(
        registry=AssuranceRegistry(),
        verifiers=[],
        agents=agents,
        policy_layers=[PolicyLayer("development")],
        security=SecurityConfig.development(),
        limits=RuntimeLimits(max_agent_depth=depth),
        **options,
    )


def build(**options: Any) -> tuple[Runtime, Recorded]:
    recorded = Recorded()
    runtime = Runtime.development(
        agents=[leaf, other, declaring, declaring_by_id, declaring_nothing, undeclared],
        audit=recorded,
        **options,
    )
    return runtime, recorded


async def test_a_declared_agent_may_be_called() -> None:
    runtime, recorded = build()
    async with runtime.run("run-1") as ctx:
        assert await declaring(ctx, "leaf") == "leaf"
        assert await declaring_by_id(ctx) == "leaf"
    assert recorded.denials() == []


async def test_an_agent_outside_the_declaration_is_denied_and_audited() -> None:
    runtime, recorded = build()
    with pytest.raises(MediationDenied) as denied:
        async with runtime.run("run-1") as ctx:
            await declaring(ctx, "other")
    assert denied.value.reason == "agent_not_declared"
    [event] = recorded.denials()
    assert event.reason_code == "agent_not_declared"
    assert event.target == f"agent:{node_id(other)}"
    assert event.agent_id == "declaring"
    caller = next(e for e in recorded.of(AuditEventType.BLOCK_STARTED) if e.agent_id == "declaring")
    assert event.parent_operation_id == caller.operation_id
    started = [e.agent_id for e in recorded.of(AuditEventType.BLOCK_STARTED)]
    assert "other" not in started


async def test_an_empty_declaration_forbids_every_agent_call() -> None:
    runtime, recorded = build()
    with pytest.raises(MediationDenied, match="agent_not_declared"):
        async with runtime.run("run-1") as ctx:
            await declaring_nothing(ctx)
    assert [e.reason_code for e in recorded.denials()] == ["agent_not_declared"]


async def test_an_undeclared_agent_may_call_anything() -> None:
    runtime, _ = build()
    async with runtime.run("run-1") as ctx:
        assert await undeclared(ctx) == "leafother"


async def test_the_declaration_binds_only_direct_calls() -> None:
    @agent(calls_agents=[undeclared])
    async def top(ctx: Context) -> str:
        return await undeclared(ctx)

    runtime = Runtime.development(agents=[top, undeclared, leaf, other])
    async with runtime.run("run-1") as ctx:
        assert await top(ctx) == "leafother"


async def test_a_bad_declaration_is_refused_when_the_agent_is_defined() -> None:
    async def plain(ctx: Context) -> None: ...

    with pytest.raises(
        SdkError, match=r"sdk/agents/agent_calls.py: calls_agents: .* must be an @agent"
    ):
        agent(calls_agents=[plain])
    with pytest.raises(
        SdkError, match=r"sdk/agents/agent_calls.py: delegates_to: .* must be an @agent"
    ):
        agent(delegates_to=[cast(Any, 3)])
    with pytest.raises(SdkError, match=r"expects a list of agents"):
        agent(calls_agents="leaf")


@agent
async def ping(ctx: Context, hops: int) -> int:
    if hops == 0:
        return 0
    return await pong(ctx, hops - 1)


@agent
async def pong(ctx: Context, hops: int) -> int:
    if hops == 0:
        return 0
    return await ping(ctx, hops - 1)


@agent
async def selfish(ctx: Context, hops: int) -> int:
    if hops == 0:
        return 0
    return 1 + await selfish(ctx, hops - 1)


async def test_a_cycle_between_agents_is_denied_by_default() -> None:
    recorded = Recorded()
    runtime = Runtime.development(agents=[ping, pong], audit=recorded)
    with pytest.raises(MediationDenied) as denied:
        async with runtime.run("run-1") as ctx:
            await ping(ctx, 3)
    assert denied.value.reason == "agent_cycle"
    [event] = recorded.denials()
    assert event.reason_code == "agent_cycle"
    assert event.target == f"agent:{node_id(ping)}"
    assert event.agent_id == "pong"


async def test_a_self_call_is_a_cycle() -> None:
    runtime = Runtime.development(agents=[selfish])
    with pytest.raises(MediationDenied, match="agent_cycle"):
        async with runtime.run("run-1") as ctx:
            await selfish(ctx, 2)


async def test_a_call_chain_without_repeats_is_not_a_cycle() -> None:
    runtime = Runtime.development(agents=[ping, pong])
    async with runtime.run("run-1") as ctx:
        assert await ping(ctx, 1) == 0
        assert await pong(ctx, 1) == 0


async def test_the_same_agent_called_twice_in_sequence_is_not_a_cycle() -> None:
    runtime = Runtime.development(agents=[leaf])
    async with runtime.run("run-1") as ctx:
        assert [await leaf(ctx), await leaf(ctx)] == ["leaf", "leaf"]


async def test_cycles_can_be_allowed_for_intended_recursion() -> None:
    runtime = Runtime.development(agents=[selfish, ping, pong], allow_agent_cycles=True)
    async with runtime.run("run-1") as ctx:
        assert await selfish(ctx, 10) == 10
        assert await ping(ctx, 6) == 0


async def test_local_runtime_exposes_the_same_cycle_option() -> None:
    for allowed in (False, True):
        runtime = local([selfish], 5, allow_agent_cycles=allowed)
        assert services_of(runtime).allow_agent_cycles is allowed


async def test_depth_beyond_the_limit_is_denied_even_when_cycles_are_allowed() -> None:
    recorded = Recorded()
    runtime = local([selfish], 5, audit=recorded, allow_agent_cycles=True)
    async with runtime.run("run-1") as ctx:
        assert await selfish(ctx, 4) == 4
    with pytest.raises(MediationDenied) as denied:
        async with runtime.run("run-2") as ctx:
            await selfish(ctx, 5)
    assert denied.value.reason == "agent_depth_exceeded"
    [event] = recorded.denials()
    assert event.reason_code == "agent_depth_exceeded"


async def test_a_long_acyclic_chain_stops_at_the_depth_limit() -> None:
    chain: list[Any] = []

    def link(index: int) -> Any:
        async def run(ctx: Context) -> int:
            if index + 1 == len(chain):
                return index
            return int(await chain[index + 1](ctx))

        run.__name__ = run.__qualname__ = f"link_{index}"
        return agent(run)

    chain.extend(link(i) for i in range(6))
    async with local(chain, 6).run("run-1") as ctx:
        assert int(await chain[0](ctx)) == 5
    with pytest.raises(MediationDenied, match="agent_depth_exceeded"):
        async with local(chain, 5).run("run-2") as ctx:
            await chain[0](ctx)


def test_the_default_depth_limit_is_two_hundred_and_must_be_positive() -> None:
    assert RuntimeLimits().max_agent_depth == 200
    with pytest.raises(SdkError, match="max_agent_depth: must be at least 1"):
        RuntimeLimits(max_agent_depth=0)


async def test_the_limit_comes_from_runtime_limits() -> None:
    runtime = local([leaf, undeclared, other], 1)
    async with runtime.run("run-1") as ctx:
        assert await leaf(ctx) == "leaf"
    with pytest.raises(MediationDenied, match="agent_depth_exceeded"):
        async with runtime.run("run-2") as ctx:
            await undeclared(ctx)


async def test_a_deep_chain_is_refused_long_before_python_recursion_fails() -> None:
    runtime = Runtime.development(agents=[selfish], allow_agent_cycles=True)
    with pytest.raises(MediationDenied, match="agent_depth_exceeded"):
        async with runtime.run("run-1") as ctx:
            await selfish(ctx, 300)
