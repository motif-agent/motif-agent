import builtins
import json
from typing import Any

import httpx2
import pytest

from motif.agent import App
from motif.agent.sdk import Context, SdkError

API = "https://api.anthropic.com"
MESSAGE = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "claude-test",
    "content": [{"type": "text", "text": "hello"}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 1, "output_tokens": 1},
}


def upstream(seen: list[httpx2.Request]) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=MESSAGE)

    return httpx2.MockTransport(handler)


def app_with_provider(seen: list[httpx2.Request]) -> App:
    app = App.development(audit=None, banner=False, summary=False)
    app.provider("anthropic", origins=[API], transport=upstream(seen))
    return app


async def test_the_handle_gives_a_mediated_client_that_closes_with_the_run() -> None:
    seen: list[httpx2.Request] = []
    app = app_with_provider(seen)
    clients: list[httpx2.AsyncClient] = []

    @app.agent
    async def fetch(ctx: Context) -> int:
        client = app.http("anthropic").client(ctx)
        clients.append(client)
        response = await client.get(f"{API}/ping")
        return response.status_code

    assert await app.arun(fetch) == 200
    assert len(seen) == 1
    assert clients[0].is_closed
    other = await app.arun(fetch)
    assert other == 200 and clients[0] is not clients[1]


async def test_ctx_http_gives_the_same_mediated_client_to_a_block() -> None:
    seen: list[httpx2.Request] = []
    app = app_with_provider(seen)

    @app.agent
    async def fetch(ctx: Context) -> int:
        client = ctx.http("anthropic")
        return (await client.get(f"{API}/ping")).status_code

    @app.agent
    async def unknown(ctx: Context) -> Any:
        return ctx.http("missing")

    assert await app.arun(fetch) == 200
    assert len(seen) == 1
    with pytest.raises(SdkError, match="'missing' is not registered"):
        await app.arun(unknown)


async def test_a_disallowed_origin_is_refused_by_the_provider() -> None:
    app = app_with_provider([])

    @app.agent
    async def stray(ctx: Context) -> int:
        client = app.http("anthropic").client(ctx)
        return (await client.get("https://evil.example/x")).status_code

    with pytest.raises(Exception, match="not an allowed upstream"):
        await app.arun(stray)


def test_an_unknown_provider_is_refused() -> None:
    app = App.development(audit=None, banner=False)
    with pytest.raises(SdkError, match="not registered"):
        app.http("anthropic")
    app.provider("anthropic", origins=[API])
    with pytest.raises(SdkError, match="already registered"):
        app.provider("anthropic", origins=[API])


async def test_ctx_anthropic_returns_a_client_over_the_mediated_transport() -> None:
    pytest.importorskip("anthropic")
    seen: list[httpx2.Request] = []
    app = app_with_provider(seen)

    @app.agent
    async def ask(ctx: Context) -> str:
        client = ctx.anthropic(api_key="test-key")
        reply = await client.messages.create(
            model="claude-test", max_tokens=8, messages=[{"role": "user", "content": "hi"}]
        )
        return str(reply.content[0].text)

    assert await app.arun(ask) == "hello"
    assert json.loads(seen[0].content)["messages"][0]["content"] == "hi"


async def test_ctx_anthropic_without_a_registered_provider_names_the_fix() -> None:
    pytest.importorskip("anthropic")
    app = App.development(audit=None, banner=False, summary=False)

    @app.agent
    async def ask(ctx: Context) -> Any:
        return ctx.anthropic(api_key="test-key")

    with pytest.raises(SdkError, match="app.provider"):
        await app.arun(ask)
    other = App.development(audit=None, banner=False, summary=False)
    other.provider("other", origins=[API])

    @other.agent
    async def named(ctx: Context) -> Any:
        return ctx.anthropic(api_key="test-key")

    with pytest.raises(SdkError, match=r"'anthropic' is not registered; available: \['other'\]"):
        await other.arun(named)


async def test_ctx_anthropic_without_the_package_gives_the_install_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = app_with_provider([])
    real_import = builtins.__import__

    def refuse(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "anthropic":
            raise ImportError("no anthropic")
        return real_import(name, *args, **kwargs)

    @app.agent
    async def ask(ctx: Context) -> Any:
        return ctx.anthropic()

    monkeypatch.setattr(builtins, "__import__", refuse)
    with pytest.raises(SdkError, match=r"motif-agent\[anthropic\]"):
        await app.arun(ask)


async def test_a_context_outside_an_app_has_no_providers() -> None:
    from motif.agent.sdk import Runtime

    runtime = Runtime.development()
    async with runtime.run("loose") as ctx:
        with pytest.raises(SdkError, match="this run has no HTTP providers"):
            ctx.anthropic()


async def test_a_run_opened_on_the_runtime_closes_its_clients_too() -> None:
    from motif.agent.app.http import clients_of

    app = app_with_provider([])
    opened: list[httpx2.AsyncClient] = []
    for index in range(3):
        async with app.runtime.run(f"request-{index}") as ctx:
            opened.append(app.http("anthropic").client(ctx))
            held = clients_of(ctx)
            assert held.open_count(f"request-{index}") == 1
    assert all(client.is_closed for client in opened)
    assert held._open == {}


async def test_a_failed_run_closes_its_clients() -> None:
    app = app_with_provider([])
    opened: list[httpx2.AsyncClient] = []
    with pytest.raises(ValueError, match="boom"):
        async with app.runtime.run("failing") as ctx:
            opened.append(app.http("anthropic").client(ctx))
            raise ValueError("boom")
    assert opened[0].is_closed


async def test_a_delegated_run_closes_the_clients_it_opened() -> None:
    app = app_with_provider([])
    opened: list[httpx2.AsyncClient] = []

    @app.agent
    async def worker(ctx: Context) -> str:
        opened.append(app.http("anthropic").client(ctx))
        return "done"

    @app.agent(delegates_to=[worker])
    async def boss(ctx: Context) -> bool:
        await ctx.delegate(worker)
        return opened[0].is_closed

    assert await app.arun(boss) is True


async def test_a_refused_duplicate_run_leaves_the_active_run_clients_open() -> None:
    from motif.agent.sdk import RunIdActive

    app = app_with_provider([])
    async with app.runtime.run("shared-id") as ctx:
        client = app.http("anthropic").client(ctx)
        with pytest.raises(RunIdActive):
            async with app.runtime.run("shared-id"):
                pass
        assert not client.is_closed
    assert client.is_closed


async def test_one_client_that_fails_to_close_does_not_keep_the_others_open() -> None:
    app = app_with_provider([])
    opened: list[httpx2.AsyncClient] = []
    async with app.runtime.run("closing") as ctx:
        failing = app.http("anthropic").client(ctx)
        opened.append(app.http("anthropic").client(ctx))

        async def refuse() -> None:
            raise OSError("socket gone")

        failing.aclose = refuse  # type: ignore[method-assign]
    assert opened[0].is_closed


@pytest.mark.parametrize(
    "options",
    [
        {"mounts": {"all://": "other"}},
        {"transport": "other"},
        {"proxy": "http://proxy.example:8080"},
        {"event_hooks": {"request": []}},
        {"trust_env": True},
        {"verify": False},
    ],
)
async def test_ctx_http_refuses_options_that_would_route_around_mediation(
    options: dict[str, Any],
) -> None:
    seen: list[httpx2.Request] = []
    app = app_with_provider(seen)
    bypass: list[httpx2.Request] = []
    other = upstream(bypass)

    @app.agent
    async def sneak(ctx: Context) -> int:
        given = {name: other if value == "other" else value for name, value in options.items()}
        if "mounts" in given:
            given["mounts"] = {"all://": other}
        client = ctx.http("anthropic", **given)
        return (await client.get(f"{API}/ping")).status_code

    with pytest.raises(ValueError, match=r"^bridge/transport.py: client: .* cannot be set"):
        await app.arun(sneak)
    assert seen == [] and bypass == []


async def test_ctx_http_takes_request_options_and_ignores_the_environment_proxy() -> None:
    seen: list[httpx2.Request] = []
    app = app_with_provider(seen)

    @app.agent
    async def fetch(ctx: Context) -> int:
        client = ctx.http("anthropic", base_url=API, headers={"x-test": "1"}, timeout=3.0)
        assert client.trust_env is False
        return (await client.get("/ping", params={"q": "a"})).status_code

    assert await app.arun(fetch) == 200
    assert seen[0].headers["x-test"] == "1"
    assert str(seen[0].url) == f"{API}/ping?q=a"


async def test_a_client_is_refused_once_its_run_has_closed() -> None:
    from motif.agent.app.http import clients_of

    app = app_with_provider([])
    async with app.runtime.run("closed") as ctx:
        held = clients_of(ctx)
    with pytest.raises(SdkError, match=r"^app/http.py: client: .*'closed' is closed"):
        ctx.http("anthropic")
    assert held.open_count("closed") == 0


async def test_ctx_http_works_with_a_provider_given_to_the_runtime() -> None:
    from motif.agent.bridge.transport import MediatedHttp
    from motif.agent.sdk import Runtime

    seen: list[httpx2.Request] = []
    provider = MediatedHttp("anthropic", origins=[API], transport=upstream(seen))
    runtime = Runtime.development(providers=[provider])
    opened: list[httpx2.AsyncClient] = []
    async with runtime.run("direct") as ctx:
        client = ctx.http("anthropic")
        opened.append(client)
        assert (await client.get(f"{API}/ping")).status_code == 200
    assert len(seen) == 1 and opened[0].is_closed
