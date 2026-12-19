import builtins
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx2
import pytest

from app_support import Recorded
from tystio.agent import App
from tystio.agent.bridge.cohere import cohere_client
from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.gemini import gemini_client
from tystio.agent.bridge.mistral import mistral_client
from tystio.agent.bridge.ollama import ollama_client
from tystio.agent.bridge.transport_httpx import httpx_transport
from tystio.agent.sdk import Context, SdkError

# Why: cohere's own response parser reads a pydantic field that pydantic deprecates; the
# warning comes from the installed SDK on every chat reply, not from the bridge.
pytestmark = pytest.mark.filterwarnings(
    "ignore:The `__fields__` attribute is deprecated:DeprecationWarning:cohere"
)
ELSEWHERE = "https://elsewhere.example"
PROMPT = [{"role": "user", "content": "hi"}]


async def ask_gemini(ctx: Context, provider: str) -> str:
    client = gemini_client(ctx, provider=provider, api_key="test-key")
    reply = await client.models.generate_content(model="gemini-test", contents="hi")
    return str(reply.text)


async def ask_mistral(ctx: Context, provider: str) -> str:
    client = mistral_client(ctx, provider=provider, api_key="test-key")
    reply = await client.chat.complete_async(model="mistral-test", messages=PROMPT)
    return str(reply.choices[0].message.content)


async def ask_cohere(ctx: Context, provider: str) -> str:
    client = cohere_client(ctx, provider=provider, api_key="test-key")
    reply = await client.chat(model="command-test", messages=PROMPT)
    return str(reply.message.content[0].text)


async def ask_ollama(ctx: Context, provider: str) -> str:
    client = ollama_client(ctx, provider=provider)
    reply = await client.chat(model="llama-test", messages=PROMPT)
    return str(reply.message.content)


@dataclass(frozen=True)
class Sdk:
    provider: str
    origin: str
    url: str
    reply: dict[str, Any]
    ask: Callable[[Context, str], Awaitable[str]]
    module: str


SDKS = [
    Sdk(
        "gemini",
        "https://generativelanguage.googleapis.com",
        "https://generativelanguage.googleapis.com/v1/models/gemini-test:generateContent",
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "hello"}]}}]},
        ask_gemini,
        "google.genai",
    ),
    Sdk(
        "mistral",
        "https://api.mistral.ai",
        "https://api.mistral.ai/v1/chat/completions",
        {
            "id": "chat-1",
            "object": "chat.completion",
            "model": "mistral-test",
            "created": 1,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "hello"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        },
        ask_mistral,
        "mistralai.client",
    ),
    Sdk(
        "cohere",
        "https://api.cohere.com",
        "https://api.cohere.com/v2/chat",
        {
            "id": "chat-1",
            "finish_reason": "COMPLETE",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "hello"}]},
        },
        ask_cohere,
        "cohere",
    ),
    Sdk(
        "ollama",
        "http://127.0.0.1:11434",
        "http://127.0.0.1:11434/api/chat",
        {
            "model": "llama-test",
            "created_at": "2026-01-01T00:00:00Z",
            "message": {"role": "assistant", "content": "hello"},
            "done": True,
        },
        ask_ollama,
        "ollama",
    ),
]
NAMES = [sdk.provider for sdk in SDKS]


class Fake:
    def __init__(self, reply: dict[str, Any]) -> None:
        self.seen: list[httpx2.Request] = []
        self._reply = reply

    def transport(self) -> httpx2.MockTransport:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.seen.append(request)
            return httpx2.Response(200, json=self._reply)

        return httpx2.MockTransport(answer)


def app_for(
    sdk: Sdk, fake: Fake, *, origin: str | None = None, name: str | None = None
) -> tuple[App, Recorded]:
    sink = Recorded()
    app = App.development(audit=sink, banner=False, summary=False)
    app.provider(
        name or sdk.provider,
        origins=[origin or sdk.origin],
        transport=fake.transport(),
        kind="model",
    )
    return app, sink


def operations(sink: Recorded) -> list[tuple[str, str | None]]:
    return [
        (str(event.event_type), event.target)
        for event in sink.events
        if str(event.event_type).startswith("operation.")
    ]


@pytest.mark.parametrize("sdk", SDKS, ids=NAMES)
async def test_the_sdk_call_is_mediated_and_audited_as_a_model_call(sdk: Sdk) -> None:
    fake = Fake(sdk.reply)
    app, sink = app_for(sdk, fake)

    @app.agent
    async def ask(ctx: Context) -> str:
        return await sdk.ask(ctx, sdk.provider)

    assert await app.arun(ask) == "hello"
    assert [str(request.url) for request in fake.seen] == [sdk.url]
    assert "hi" in json.dumps(json.loads(fake.seen[0].content))
    target = f"model_call:{sdk.provider}.http"
    assert operations(sink) == [
        ("operation.authorized", target),
        ("operation.completed", target),
    ]


@pytest.mark.parametrize("sdk", SDKS, ids=NAMES)
async def test_the_sdk_uses_the_provider_it_is_given(sdk: Sdk) -> None:
    fake = Fake(sdk.reply)
    app, sink = app_for(sdk, fake, name="chosen")

    @app.agent
    async def ask(ctx: Context) -> str:
        return await sdk.ask(ctx, "chosen")

    assert await app.arun(ask) == "hello"
    assert operations(sink)[-1] == ("operation.completed", "model_call:chosen.http")


@pytest.mark.parametrize("sdk", SDKS, ids=NAMES)
async def test_an_origin_the_provider_does_not_allow_is_refused_before_it_leaves(sdk: Sdk) -> None:
    fake = Fake(sdk.reply)
    app, sink = app_for(sdk, fake, origin=ELSEWHERE)

    @app.agent
    async def ask(ctx: Context) -> str:
        return await sdk.ask(ctx, sdk.provider)

    with pytest.raises(RequestRefused, match="is not an allowed upstream"):
        await app.arun(ask)
    assert fake.seen == []
    assert operations(sink)[-1] == ("operation.failed", f"model_call:{sdk.provider}.http")


@pytest.mark.parametrize("sdk", SDKS, ids=NAMES)
async def test_an_unregistered_provider_names_the_fix(sdk: Sdk) -> None:
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake, name="other")

    @app.agent
    async def ask(ctx: Context) -> str:
        return await sdk.ask(ctx, sdk.provider)

    with pytest.raises(SdkError, match=rf"'{sdk.provider}' is not registered; available"):
        await app.arun(ask)
    assert fake.seen == []


@pytest.mark.parametrize("sdk", SDKS, ids=NAMES)
async def test_a_missing_sdk_gives_the_install_hint(
    monkeypatch: pytest.MonkeyPatch, sdk: Sdk
) -> None:
    app, _ = app_for(sdk, Fake(sdk.reply))
    real_import = builtins.__import__

    def refuse(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == sdk.module:
            raise ImportError(f"no {name}")
        return real_import(name, *args, **kwargs)

    @app.agent
    async def ask(ctx: Context) -> str:
        return await sdk.ask(ctx, sdk.provider)

    monkeypatch.setattr(builtins, "__import__", refuse)
    hint = rf"^bridge/{sdk.provider}.py: .*tystio-agent\[{sdk.provider}\]"
    with pytest.raises(SdkError, match=hint):
        await app.arun(ask)


def bypassing(field: str) -> Any:
    if field == "httpx_async_client":
        return httpx2.AsyncClient()
    if field == "httpx_client":
        return httpx2.Client()
    return {}


@pytest.mark.parametrize(
    "field", ["httpx_async_client", "httpx_client", "async_client_args", "client_args"]
)
async def test_gemini_refuses_http_options_that_would_route_around_mediation(field: str) -> None:
    sdk = SDKS[0]
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake)
    value = bypassing(field)

    @app.agent
    async def ask(ctx: Context) -> Any:
        return gemini_client(ctx, api_key="test-key", http_options={field: value})

    with pytest.raises(ValueError, match=rf"^bridge/gemini.py: http_options: {field} cannot be"):
        await app.arun(ask)
    assert fake.seen == []


async def test_gemini_refuses_an_http_option_it_does_not_know(monkeypatch: Any) -> None:
    from google.genai import types

    class NewerHttpOptions(types.HttpOptions):
        transport: Any = None

    monkeypatch.setattr(types, "HttpOptions", NewerHttpOptions)
    sdk = SDKS[0]
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake)

    @app.agent
    async def ask(ctx: Context) -> Any:
        return gemini_client(ctx, api_key="test-key", http_options={"transport": object()})

    with pytest.raises(ValueError, match=r"^bridge/gemini.py: http_options: transport cannot be"):
        await app.arun(ask)
    assert fake.seen == []


async def test_gemini_keeps_the_http_options_that_shape_the_request() -> None:
    sdk = SDKS[0]
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake)

    @app.agent
    async def ask(ctx: Context) -> str:
        options = {"api_version": "v1beta", "headers": {"x-test": "1"}}
        client = gemini_client(ctx, api_key="test-key", http_options=options)
        reply = await client.models.generate_content(model="gemini-test", contents="hi")
        return str(reply.text)

    assert await app.arun(ask) == "hello"
    assert fake.seen[0].url.path == "/v1beta/models/gemini-test:generateContent"
    assert fake.seen[0].headers["x-test"] == "1"


async def test_mistral_refuses_a_synchronous_call_that_mediation_would_not_see() -> None:
    sdk = SDKS[1]
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake)

    @app.agent
    async def ask(ctx: Context) -> Any:
        client = mistral_client(ctx, api_key="test-key")
        return client.chat.complete(model="mistral-test", messages=PROMPT)

    @app.agent
    async def build(ctx: Context) -> Any:
        client = mistral_client(ctx, api_key="test-key")
        stand_in = client.sdk_configuration.client
        stand_in.close()
        return stand_in.build_request("GET", "https://api.mistral.ai/v1/models")

    refused = r"^bridge/mistral.py: client: synchronous calls are not mediated"
    for entry in (ask, build):
        with pytest.raises(SdkError, match=refused):
            await app.arun(entry)
    assert fake.seen == []


@pytest.mark.parametrize("option", ["transport", "mounts", "proxy", "trust_env", "verify"])
async def test_ollama_refuses_options_that_would_route_around_mediation(option: str) -> None:
    sdk = SDKS[3]
    app, _ = app_for(sdk, Fake(sdk.reply))

    @app.agent
    async def ask(ctx: Context) -> Any:
        given: dict[str, Any] = {option: None}
        return ollama_client(ctx, **given)

    with pytest.raises(ValueError, match=rf"^bridge/ollama.py: options: {option} cannot be set"):
        await app.arun(ask)


async def test_ollama_reaches_a_host_it_is_given_and_ignores_the_environment_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.invalid:3128")
    sdk = SDKS[3]
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake, origin="http://gpu.internal:11434")

    @app.agent
    async def ask(ctx: Context) -> str:
        client = ollama_client(ctx, host="http://gpu.internal:11434", headers={"x-test": "1"})
        reply = await client.chat(model="llama-test", messages=PROMPT)
        return str(reply.message.content)

    assert await app.arun(ask) == "hello"
    assert str(fake.seen[0].url) == "http://gpu.internal:11434/api/chat"
    assert fake.seen[0].headers["x-test"] == "1"


async def test_cohere_ignores_the_environment_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    sdk = SDKS[2]
    fake = Fake(sdk.reply)
    app, _ = app_for(sdk, fake)

    @app.agent
    async def ask(ctx: Context) -> str:
        return await sdk.ask(ctx, sdk.provider)

    assert await app.arun(ask) == "hello"
    assert len(fake.seen) == 1


async def test_closing_an_httpx_transport_leaves_the_run_s_client_open() -> None:
    sdk = SDKS[3]
    app, _ = app_for(sdk, Fake(sdk.reply))
    from tystio.agent.bridge import http

    async with app.runtime.run("closing") as ctx:
        mediated = http.client(ctx, sdk.provider)
        await httpx_transport(mediated).aclose()
        assert not mediated.is_closed
    assert mediated.is_closed
