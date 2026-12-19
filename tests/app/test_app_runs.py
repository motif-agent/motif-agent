import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app_support import Recorded
from tystio.agent import App, Module
from tystio.agent.app.registry import declares_key
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.platform.clock import wall_clock
from tystio.agent.sdk import Context, ReleaseResult, SdkError
from tystio.agent.sdk.agents.nodes import node_spec_of
from tystio.agent.sdk.agents.tool_keys import KeyScope, ToolKey
from tystio.agent.sdk.execution.development import FaultProfile, VirtualClock
from tystio.agent.sdk.execution.runtime import services_of


def development(**options: Any) -> App:
    options.setdefault("audit", None)
    options.setdefault("banner", False)
    options.setdefault("summary", False)
    return App.development(**options)


async def test_an_app_agent_declares_and_runs_a_delegation() -> None:
    sink = Recorded()
    app = development(audit=sink)

    @app.agent
    async def worker(ctx: Context, n: int) -> ReleaseResult:
        return await ctx.release({"n": n})

    @app.agent(delegates_to=[worker])
    async def boss(ctx: Context) -> Any:
        delegated = await ctx.delegate(worker, 3)
        return delegated.value

    assert await app.arun(boss, run_id="parent") == {"n": 3}
    delegations = [
        e
        for e in sink.events
        if e.event_type is AuditEventType.BLOCK_STARTED and e.attributes.get("unit") == "delegate"
    ]
    assert len(delegations) == 1
    assert delegations[0].run_id == "parent"
    child = delegations[0].attributes["child_run"]
    assert any(
        e.event_type is AuditEventType.RUN_COMPLETED and e.run_id == child for e in sink.events
    )


async def test_an_app_agent_without_a_declaration_cannot_delegate() -> None:
    app = development()

    @app.agent
    async def worker(ctx: Context) -> str:
        return "done"

    @app.agent
    async def boss(ctx: Context) -> Any:
        return await ctx.delegate(worker)

    with pytest.raises(MediationDenied, match="delegation_not_declared"):
        await app.arun(boss)


async def test_an_app_agent_limits_the_agents_it_calls() -> None:
    app = development()

    @app.agent
    async def allowed(ctx: Context) -> str:
        return "allowed"

    @app.agent
    async def other(ctx: Context) -> str:
        return "other"

    @app.agent(calls_agents=[allowed])
    async def caller(ctx: Context, target: str) -> str:
        return await (allowed(ctx) if target == "allowed" else other(ctx))

    assert await app.arun(caller, target="allowed") == "allowed"
    with pytest.raises(MediationDenied, match="agent_not_declared"):
        await app.arun(caller, target="other")


def test_a_module_agent_passes_both_declarations_to_the_sdk() -> None:
    module = Module("team")

    @module.agent
    async def worker(ctx: Context) -> str:
        return "done"

    @module.agent(calls_agents=[worker], delegates_to=[worker])
    async def lead(ctx: Context) -> str:
        return "lead"

    spec = node_spec_of(lead)
    worker_spec = node_spec_of(worker)
    assert spec is not None and worker_spec is not None
    assert spec.calls_agents == frozenset({worker_spec.node_id})
    assert spec.delegates_to == frozenset({worker_spec.node_id})


async def test_arun_inside_a_running_agent_is_refused() -> None:
    sink = Recorded()
    app = development(audit=sink)
    seen: list[str] = []

    @app.agent
    async def inner(ctx: Context) -> str:
        return "inner"

    @app.agent
    async def outer(ctx: Context) -> str:
        with pytest.raises(SdkError) as refused:
            await app.arun("inner")
        seen.append(str(refused.value))
        return await inner(ctx)

    assert await app.arun(outer, run_id="outer-run") == "inner"
    assert seen[0].startswith("app/application.py: arun: run 'outer-run' is already in progress")
    assert "call the agent directly with ctx, or use ctx.delegate" in seen[0]
    assert {e.run_id for e in sink.events} == {"outer-run"}


async def test_run_from_a_thread_of_a_running_agent_is_refused() -> None:
    app = development()

    @app.agent
    async def inner(ctx: Context) -> str:
        return "inner"

    @app.agent
    async def outer(ctx: Context) -> str:
        refused = "app/application.py: run: run 'threaded' is already in progress"
        with pytest.raises(SdkError, match=refused):
            await asyncio.to_thread(app.run, "inner")
        return "outer"

    assert await app.arun(outer, run_id="threaded") == "outer"


async def test_arun_inside_a_run_opened_on_the_runtime_is_refused() -> None:
    app = development()

    @app.agent
    async def inner(ctx: Context) -> str:
        return "inner"

    async with app.runtime.run("direct"):
        with pytest.raises(SdkError, match="use ctx.delegate"):
            await app.arun(inner)
    assert await app.arun(inner) == "inner"


async def test_independent_runs_in_separate_tasks_are_still_allowed() -> None:
    app = development()

    @app.agent
    async def echo(ctx: Context, n: int) -> int:
        await asyncio.sleep(0)
        return n

    assert await asyncio.gather(*(app.arun(echo, n=n) for n in range(5))) == [0, 1, 2, 3, 4]


async def test_a_task_that_outlives_its_run_may_start_a_new_one() -> None:
    app = development()
    release = asyncio.Event()
    later: list[asyncio.Task[Any]] = []

    @app.agent
    async def echo(ctx: Context) -> str:
        return "later"

    async def afterwards() -> Any:
        await release.wait()
        return await app.arun(echo)

    @app.agent
    async def spawns(ctx: Context) -> str:
        later.append(asyncio.create_task(afterwards()))
        return "spawned"

    assert await app.arun(spawns) == "spawned"
    release.set()
    assert await later[0] == "later"


async def test_a_failing_run_closer_is_logged_and_does_not_change_the_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = development()
    closed: list[str] = []

    @app.agent
    async def echo(ctx: Context) -> str:
        return "ok"

    async def broken(run_id: str) -> None:
        raise OSError("closer broke")

    async def record(run_id: str) -> None:
        closed.append(run_id)

    services_of(app.runtime)._runs.add_closer(broken)
    services_of(app.runtime)._runs.add_closer(record)
    with caplog.at_level(logging.WARNING):
        assert await app.arun(echo, run_id="closing") == "ok"
    assert closed == ["closing"]
    assert "sdk/execution/runs.py: run: 'closing': a run closer failed" in caplog.text


def test_the_development_app_uses_the_real_clock() -> None:
    app = development()
    assert services_of(app.runtime).clock is wall_clock
    assert abs(services_of(app.runtime).clock() - datetime.now(UTC)) < timedelta(minutes=1)


async def test_the_development_app_stamps_the_run_identity_with_the_real_time() -> None:
    sink = Recorded()
    app = development(audit=sink)

    @app.agent
    async def echo(ctx: Context) -> str:
        return "ok"

    await app.arun(echo, run_id="timed")
    identity = sink.events[0].attributes["run_identity"]
    stamp = datetime.strptime(identity.split("_")[0], "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=UTC)
    assert abs(stamp - datetime.now(UTC)) < timedelta(minutes=1)


def test_a_clock_in_runtime_options_wins_over_the_real_clock() -> None:
    clock = VirtualClock()
    assert services_of(development(runtime_options={"clock": clock}).runtime).clock is clock


def test_simulated_latency_keeps_the_virtual_clock() -> None:
    faults = FaultProfile(latency=timedelta(seconds=1))
    app = development(runtime_options={"fidelity": "remote", "faults": faults})
    assert isinstance(services_of(app.runtime).clock, VirtualClock)


@pytest.mark.parametrize(
    ("source", "scope", "keyed"),
    [
        (None, None, False),
        (None, "explicit", True),
        (None, "call", True),
        ("order_id", "run", True),
        ("order_id", "global", True),
    ],
)
def test_a_tool_key_declaration_counts_the_call_scope(
    source: str | None, scope: KeyScope | None, keyed: bool
) -> None:
    assert declares_key(ToolKey(source, scope)) is keyed
