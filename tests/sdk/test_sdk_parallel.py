import asyncio
import inspect
from typing import Any

import pytest

from multi_agent_support import Recorded, echo
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.sdk import Context, RunNotActive, Runtime, SdkError, agent
from waiting import park, run_ready_tasks, until


async def test_parallel_returns_results_in_input_order() -> None:
    @agent
    async def entry(ctx: Context) -> list[Any]:
        async def slow() -> str:
            await run_ready_tasks()
            return "slow"

        async def fast() -> str:
            return "fast"

        return await ctx.parallel(slow(), fast, lambda: fast())

    runtime = Runtime.development(agents=[entry])
    async with runtime.run("run-1") as ctx:
        assert await entry(ctx) == ["slow", "fast", "fast"]


async def test_parallel_without_calls_returns_an_empty_list() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        assert await ctx.parallel() == []


async def test_parallel_rejects_arguments_that_are_not_awaitable_or_callable() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:

        async def fine() -> int:
            return 1

        coroutine = fine()
        with pytest.raises(SdkError, match=r"sdk/execution/parallel.py: parallel: argument 1"):
            await ctx.parallel(coroutine, 42)
        assert inspect.getcoroutinestate(coroutine) == inspect.CORO_CLOSED


async def test_parallel_rejects_a_callable_that_does_not_return_an_awaitable() -> None:
    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        with pytest.raises(SdkError, match=r"sdk/execution/parallel.py: parallel: .* returned int"):
            await ctx.parallel(lambda: 1)


async def test_parallel_raises_the_first_error_itself_and_cancels_the_rest() -> None:
    cancelled: list[str] = []
    started = asyncio.Event()

    async def sibling(name: str) -> None:
        started.set()
        try:
            await park()
        except asyncio.CancelledError:
            cancelled.append(name)
            raise

    async def failing() -> None:
        await started.wait()
        raise ValueError("boom")

    runtime = Runtime.development(models={"m": echo})
    with pytest.raises(ValueError, match="boom") as raised:
        async with runtime.run("run-1") as ctx:
            await ctx.parallel(sibling("a"), failing(), sibling("b"))

    assert sorted(cancelled) == ["a", "b"]
    assert not isinstance(raised.value, BaseExceptionGroup)


async def test_parallel_keeps_every_simultaneous_failure_visible() -> None:
    async def failing(error: Exception) -> None:
        raise error

    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        with pytest.raises(ValueError, match="first") as raised:
            await ctx.parallel(failing(ValueError("first")), failing(KeyError("second")))

    notes = getattr(raised.value, "__notes__", [])
    assert len(notes) == 1
    assert "KeyError" in notes[0] and "second" in notes[0]


async def test_parallel_waits_for_cancelled_children_before_it_raises() -> None:
    finished: list[str] = []

    async def cleanup_slowly() -> None:
        try:
            await park()
        except asyncio.CancelledError:
            await run_ready_tasks()
            finished.append("cleaned")
            raise

    async def failing() -> None:
        await asyncio.sleep(0)
        raise RuntimeError("stop")

    runtime = Runtime.development()
    async with runtime.run("run-1") as ctx:
        with pytest.raises(RuntimeError, match="stop"):
            await ctx.parallel(cleanup_slowly(), failing())
        assert finished == ["cleaned"]


async def test_parallel_cancellation_ends_before_the_run_closes() -> None:
    recorded = Recorded()
    seen: list[str] = []

    @agent
    async def entry(ctx: Context) -> None:
        async def writes(name: str) -> None:
            try:
                await park()
            except asyncio.CancelledError:
                seen.append(f"{name}:cancelled")
                raise

        async def fails() -> None:
            await run_ready_tasks()
            raise ValueError("child failed")

        await ctx.parallel(writes("a"), writes("b"), fails())

    runtime = Runtime.development(agents=[entry], audit=recorded)
    with pytest.raises(ValueError, match="child failed"):
        async with runtime.run("run-1") as ctx:
            await entry(ctx)

    assert sorted(seen) == ["a:cancelled", "b:cancelled"]
    [failed] = recorded.of(AuditEventType.RUN_FAILED)
    assert failed.reason_code == "ValueError"
    assert recorded.denials() == []


async def test_gather_leaves_siblings_alive_and_they_die_with_run_not_active() -> None:
    outcomes: dict[str, str] = {}
    gate = asyncio.Event()

    async def sibling(ctx: Context) -> None:
        await gate.wait()
        try:
            await ctx.call("m", "call", {"q": 1}, effect_id="e-gather")
        except RunNotActive:
            outcomes["gather"] = "RunNotActive"

    async def failing() -> None:
        raise ValueError("boom")

    runtime = Runtime.development(models={"m": echo})
    with pytest.raises(ValueError, match="boom"):
        async with runtime.run("run-1") as ctx:
            tasks = [asyncio.ensure_future(sibling(ctx)), asyncio.ensure_future(failing())]
            await asyncio.gather(*tasks)
    gate.set()
    await until(lambda: "gather" in outcomes)
    assert outcomes == {"gather": "RunNotActive"}


async def test_parallel_siblings_never_see_run_not_active() -> None:
    outcomes: list[str] = []
    gate = asyncio.Event()

    async def sibling(ctx: Context) -> None:
        try:
            await gate.wait()
            await ctx.call("m", "call", {"q": 1}, effect_id="e-parallel")
            outcomes.append("ran")
        except asyncio.CancelledError:
            outcomes.append("cancelled")
            raise
        except RunNotActive:
            outcomes.append("RunNotActive")

    async def failing() -> None:
        raise ValueError("boom")

    runtime = Runtime.development(models={"m": echo})
    with pytest.raises(ValueError, match="boom"):
        async with runtime.run("run-1") as ctx:
            await ctx.parallel(lambda: sibling(ctx), failing)
    gate.set()
    await until(lambda: bool(outcomes))
    assert outcomes == ["cancelled"]


async def test_parallel_with_a_limit_keeps_order_and_bounds_calls_in_flight() -> None:
    in_flight = 0
    peak = 0

    async def work(number: int) -> int:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0)
        in_flight -= 1
        return number

    async with Runtime.development(models={}).run("bounded") as ctx:
        results = await ctx.parallel(*(work(n) for n in range(10)), lambda: work(10), limit=3)
    assert results == list(range(11))
    assert peak == 3


async def test_parallel_with_a_limit_raises_the_first_failure_and_closes_unstarted_calls() -> None:
    started: list[str] = []

    async def failing() -> None:
        started.append("failing")
        raise ValueError("boom")

    async def later(name: str) -> None:
        started.append(name)
        await park()

    async with Runtime.development(models={}).run("bounded-fail") as ctx:
        with pytest.raises(ValueError, match="boom"):
            await ctx.parallel(failing(), later("a"), later("b"), limit=1)
    assert started == ["failing"]


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
async def test_parallel_rejects_a_limit_that_is_not_a_positive_integer(limit: Any) -> None:
    async def never() -> None:
        raise AssertionError("must not run")

    async with Runtime.development(models={}).run("bad-limit") as ctx:
        with pytest.raises(SdkError, match="limit must be a positive integer"):
            await ctx.parallel(never(), limit=limit)
