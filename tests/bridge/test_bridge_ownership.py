import asyncio

import httpx2
import pytest

from bridge_fakes import API, running
from motif.agent import App
from motif.agent.bridge import transport as transport_module
from motif.agent.bridge.transport import EnvironmentTransport, MediatedHttp
from motif.agent.bridge.transport_httpx import httpx_transport


class CountingTransport(httpx2.AsyncBaseTransport):
    def __init__(self, *, delay: float = 0.0) -> None:
        self.closed = 0
        self._delay = delay

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"ok": True})

    async def aclose(self) -> None:
        self.closed += 1
        await asyncio.sleep(self._delay)


async def test_an_injected_transport_is_borrowed_and_never_closed() -> None:
    shared = CountingTransport()
    seam = MediatedHttp("llm", origins=[API], transport=shared, kind="model")
    await seam.aclose()
    await seam.aclose()
    assert shared.closed == 0


async def test_app_aclose_leaves_an_application_owned_transport_open() -> None:
    shared = CountingTransport()
    app = App.development(banner=False, summary=False, trace=False, audit=None)
    app.provider("llm", origins=[API], transport=shared, kind="model")
    await app.aclose()
    assert shared.closed == 0


async def test_an_owned_transport_is_closed_exactly_once_on_repeated_and_concurrent_aclose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[CountingTransport] = []

    def make() -> CountingTransport:
        created.append(CountingTransport(delay=0.01))
        return created[-1]

    monkeypatch.setattr(transport_module, "EnvironmentTransport", make)
    seam = MediatedHttp("llm", origins=[API], kind="model")
    await asyncio.gather(seam.aclose(), seam.aclose(), seam.aclose())
    await seam.aclose()
    assert [t.closed for t in created] == [1]


async def test_concurrent_callers_wait_until_the_owned_transport_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = asyncio.Event()
    finished: list[str] = []

    class Slow(CountingTransport):
        async def aclose(self) -> None:
            self.closed += 1
            await release.wait()

    owned = Slow()
    monkeypatch.setattr(transport_module, "EnvironmentTransport", lambda: owned)
    seam = MediatedHttp("llm", origins=[API], kind="model")

    async def close(name: str) -> None:
        await seam.aclose()
        finished.append(name)

    first = asyncio.create_task(close("first"))
    second = asyncio.create_task(close("second"))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert finished == []
    release.set()
    await asyncio.gather(first, second)
    assert sorted(finished) == ["first", "second"]
    assert owned.closed == 1


async def test_the_default_environment_transport_is_owned_and_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed: list[EnvironmentTransport] = []
    real_aclose = EnvironmentTransport.aclose

    async def counted(self: EnvironmentTransport) -> None:
        closed.append(self)
        await real_aclose(self)

    monkeypatch.setattr(EnvironmentTransport, "aclose", counted)
    seam = MediatedHttp("llm", origins=[API], kind="model")
    assert isinstance(seam._upstream, EnvironmentTransport)
    await seam.aclose()
    await seam.aclose()
    assert closed == [seam._upstream]


async def test_the_httpx_bridge_closes_its_own_client_once_and_leaves_the_upstream_open() -> None:
    shared = CountingTransport()
    seam = MediatedHttp("llm", origins=[API], transport=shared, kind="model")
    async with running(seam) as ctx:
        bridge = httpx_transport(seam, ctx)
        await asyncio.gather(bridge.aclose(), bridge.aclose())
        await bridge.aclose()
        assert bridge._client.is_closed
    assert shared.closed == 0
