import asyncio
from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.sdk import Context, RuntimeClosed, SdkError


async def test_app_drain_waits_for_the_run_in_progress_and_refuses_new_ones() -> None:
    entered, release = asyncio.Event(), asyncio.Event()
    app = App.development(audit=None, trace=None, banner=False, summary=False)

    async def slow_model(request: dict[str, Any]) -> dict[str, Any]:
        entered.set()
        await release.wait()
        return {"text": "done"}

    app.model("slow", slow_model)

    @app.agent
    async def ask(ctx: Context) -> Any:
        reply = await ctx.model("slow", {"q": 1})
        return await ctx.release(reply)

    running = asyncio.create_task(app.arun(ask))
    await entered.wait()
    closing = asyncio.create_task(app.aclose(drain_seconds=5))
    await asyncio.sleep(0)
    with pytest.raises(RuntimeClosed):
        await app.arun(ask)
    assert not closing.done()
    release.set()
    result = await running
    await closing
    assert result.value == {"text": "done"}


def _app_with_provider() -> tuple[App, Any]:
    app = App.development(audit=None, trace=None, banner=False, summary=False)
    provider = app.provider("p", origins=["https://api.example.test"], kind="model")
    closed: list[bool] = []
    original = provider.aclose

    async def watched() -> None:
        closed.append(True)
        await original()

    provider.aclose = watched
    provider.closed_calls = closed
    return app, provider


async def test_app_aclose_keeps_providers_open_while_the_drain_is_cancelled() -> None:
    entered, release = asyncio.Event(), asyncio.Event()
    app, provider = _app_with_provider()

    async def slow_model(request: dict[str, Any]) -> dict[str, Any]:
        entered.set()
        await release.wait()
        return {"text": "done"}

    app.model("slow", slow_model)

    @app.agent
    async def ask(ctx: Context) -> Any:
        return await ctx.release(await ctx.model("slow", {}))

    running = asyncio.create_task(app.arun(ask))
    await entered.wait()
    closing = asyncio.create_task(app.aclose(drain_seconds=5))
    await asyncio.sleep(0)
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    assert not provider.closed_calls
    release.set()
    await running
    await app.aclose(drain_seconds=5)
    assert provider.closed_calls


async def test_app_aclose_keeps_providers_open_when_drain_seconds_is_invalid() -> None:
    app, provider = _app_with_provider()
    _ = app.runtime
    with pytest.raises(Exception, match="drain_seconds"):
        await app.aclose(drain_seconds=-1)
    assert not provider.closed_calls
    assert not app.runtime.closed
    await app.aclose()
    assert provider.closed_calls


async def test_app_aclose_closes_every_provider_even_when_one_fails() -> None:
    app = App.development(audit=None, trace=None, banner=False, summary=False)
    first = app.provider("a", origins=["https://a.example.test"], kind="model")
    second = app.provider("b", origins=["https://b.example.test"], kind="model")
    closed: list[str] = []
    original = second.aclose

    async def broken() -> None:
        raise RuntimeError("close failed")

    async def watched() -> None:
        closed.append("b")
        await original()

    first.aclose = broken
    second.aclose = watched
    with pytest.raises(RuntimeError, match="close failed"):
        await app.aclose()
    assert closed == ["b"]


async def test_a_closed_app_refuses_registration_and_runs_and_closes_its_providers_once() -> None:
    app, provider = _app_with_provider()
    await app.aclose()
    await app.aclose()
    assert app.closed
    assert provider.closed_calls == [True]

    async def echo(request: dict[str, Any]) -> dict[str, Any]:
        return request

    with pytest.raises(RuntimeClosed, match=r"app/application.py: model: the app is closed"):
        app.model("echo", echo)
    with pytest.raises(RuntimeClosed, match=r"app/application.py: agent: the app is closed"):

        @app.agent
        async def late(ctx: Context) -> Any:
            return None

    with pytest.raises(RuntimeClosed, match=r"app/application.py: runtime: the app is closed"):
        app.runtime  # noqa: B018 — reading the property is the refused act


async def test_closing_a_built_app_refuses_further_runs() -> None:
    app = App.development(audit=None, trace=None, banner=False, summary=False)

    @app.agent
    async def hello(ctx: Context) -> str:
        return "hi"

    assert await app.arun("hello") == "hi"
    await app.aclose()
    await app.aclose()
    with pytest.raises(RuntimeClosed):
        await app.arun("hello")


def test_synchronous_runs_share_one_loop_and_close_ends_it() -> None:
    app = App.development(audit=None, trace=None, banner=False, summary=False)

    @app.agent
    async def loop_id(ctx: Context) -> int:
        return id(asyncio.get_running_loop())

    assert app.run("loop_id") == app.run("loop_id")
    with pytest.raises(SdkError, match="close it with close"):
        asyncio.run(app.aclose())
    app.close()
    assert app.closed
    with pytest.raises(RuntimeClosed):
        app.run("loop_id")
