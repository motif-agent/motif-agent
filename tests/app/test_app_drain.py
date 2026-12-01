"""App.aclose(drain_seconds=...) lets an in-flight run finish before anything is closed."""

import asyncio
from typing import Any

import pytest

from motif.agent import App
from motif.agent.sdk import Context, RuntimeClosed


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
