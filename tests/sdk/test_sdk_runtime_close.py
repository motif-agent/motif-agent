import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from app_support import TEST_PRINCIPAL, secure_kwargs
from motif.agent import App
from motif.agent.core.effects.journal import EffectMeta
from motif.agent.core.effects.state import RecoveryMode
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.ext.audit.asynchronous import AsyncJsonlAuditSink
from motif.agent.sdk import Context, Runtime, SdkError
from motif.agent.sdk.execution.runtime import services_of


async def test_closing_a_runtime_closes_its_sink_and_journal_and_refuses_new_runs(
    tmp_path: Path,
) -> None:
    sink = AsyncJsonlAuditSink(tmp_path / "audit.jsonl")
    kwargs = secure_kwargs(tmp_path)
    kwargs["audit"] = sink
    app = App.secure(**kwargs)

    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    assert await app.arun("plain", principal=TEST_PRINCIPAL) is None
    journal = kwargs["journal"]
    await app.aclose()
    await app.aclose()
    assert app.runtime.closed
    assert sink.closed
    meta = EffectMeta((OperationKind.TOOL_CALL, "crm", "update"), "a" * 64, RecoveryMode.NONE)
    with pytest.raises(Exception, match="closed"):
        journal.begin("after-close", meta)
    with pytest.raises(SdkError, match="runtime is closed"):
        await app.arun("plain", principal=TEST_PRINCIPAL)


async def test_closing_an_app_closes_the_provider_connections_it_owns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from motif.agent.bridge import transport

    closed: list[str] = []

    class Upstream:
        def __init__(self, name: str) -> None:
            self.name = name

        async def handle_async_request(self, request: Any) -> Any:
            raise AssertionError("not called")

        async def aclose(self) -> None:
            closed.append(self.name)

    monkeypatch.setattr(transport, "EnvironmentTransport", lambda: Upstream("owned"))
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    app.provider("anthropic", origins=["https://api.anthropic.com"], kind="model")
    app.provider(
        "shared", origins=["https://api.openai.com"], transport=Upstream("borrowed"), kind="model"
    )
    _ = app.runtime
    await app.aclose()
    assert closed == ["owned"]
    assert app.runtime.closed


def test_the_fastapi_lifespan_closes_the_runtime_when_the_server_stops() -> None:
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from motif.agent.ext.integrations.fastapi import install

    runtime = Runtime.development()
    api = fastapi.FastAPI()
    install(api, runtime)
    with TestClient(api):
        assert not runtime.closed
    assert runtime.closed


async def test_a_close_after_a_failed_drain_still_releases_the_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = Runtime.development()

    async def broken(seconds: float, caller: Any) -> None:
        raise RuntimeError("drain: broken")

    monkeypatch.setattr(services_of(runtime)._runs, "drain", broken)
    with pytest.raises(RuntimeError, match="drain: broken"):
        await runtime.aclose(drain_seconds=1)
    assert not runtime.released
    monkeypatch.undo()
    await runtime.aclose()
    assert runtime.released


async def test_a_run_ending_on_another_loop_as_the_drain_starts_waiting_wakes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = Runtime.development()
    entered = threading.Event()
    finish = threading.Event()
    left = threading.Event()

    async def held_run() -> None:
        async with runtime.run("elsewhere"):
            entered.set()
            await asyncio.to_thread(finish.wait, 5)
        left.set()

    thread = threading.Thread(target=lambda: asyncio.run(held_run()))
    thread.start()
    assert await asyncio.to_thread(entered.wait, 5)
    pending = services_of(runtime)._runs.other_tasks
    seen: list[int] = []

    def ending_meanwhile(caller: Any) -> list[Any]:
        tasks = pending(caller)
        if not seen:
            seen.append(len(tasks))
            finish.set()
            left.wait(0.2)
        return tasks

    monkeypatch.setattr(services_of(runtime)._runs, "other_tasks", ending_meanwhile)
    started = time.monotonic()
    await runtime.aclose(drain_seconds=5)
    elapsed = time.monotonic() - started
    thread.join(5)
    assert seen == [1]
    assert left.is_set()
    assert elapsed < 2
