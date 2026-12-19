from typing import Any

import httpx2
import pytest
from google.oauth2.credentials import Credentials
from openai import AsyncAzureOpenAI, AsyncOpenAI

from app_support import Recorded
from tystio.agent import App
from tystio.agent.bridge import http
from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.gemini import gemini_client
from tystio.agent.bridge.transport import CredentialTransport
from tystio.agent.ext.redaction import WITHHELD, withheld
from tystio.agent.sdk import Context

AZURE = "https://example-resource.openai.azure.com"
API_VERSION = "2024-10-21"
REAL_KEY = "azure-real-key-0123456789"
PLACEHOLDER_KEY = "placeholder-key"
VERTEX = "https://us-central1-aiplatform.googleapis.com"
PROMPT: Any = [{"role": "user", "content": "hi"}]
COMPLETION = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 1,
    "model": "test-model",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "hello"},
            "finish_reason": "stop",
        }
    ],
}
UNTYPED_CREDENTIALS: Any = Credentials
GEMINI_REPLY = {"candidates": [{"content": {"role": "model", "parts": [{"text": "hello"}]}}]}


class Fake:
    def __init__(self, reply: dict[str, Any]) -> None:
        self.seen: list[httpx2.Request] = []
        self._reply = reply

    def transport(self) -> httpx2.MockTransport:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.seen.append(request)
            return httpx2.Response(200, json=self._reply)

        return httpx2.MockTransport(answer)


class Described:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    def __call__(self, described: Any) -> None:
        self.requests.append(dict(described))


async def test_azure_openai_is_mediated_and_its_api_key_stays_out_of_the_record() -> None:
    fake, described, sink = Fake(COMPLETION), Described(), Recorded()
    app = App.development(audit=sink, banner=False, summary=False)
    keyed = CredentialTransport(key=REAL_KEY, header="api-key", upstream=fake.transport())
    app.provider("azure-openai", origins=[AZURE], transport=keyed, inspect=described, kind="model")

    @app.agent
    async def ask(ctx: Context) -> str:
        client = AsyncAzureOpenAI(
            azure_endpoint=AZURE,
            api_version=API_VERSION,
            api_key=PLACEHOLDER_KEY,
            http_client=http.client(ctx, "azure-openai"),
        )
        reply = await client.chat.completions.create(model="gpt-deployment", messages=PROMPT)
        return str(reply.choices[0].message.content)

    assert await app.arun(ask) == "hello"
    sent = fake.seen[0]
    assert sent.url.path == "/openai/deployments/gpt-deployment/chat/completions"
    assert sent.url.params["api-version"] == API_VERSION
    assert sent.headers["api-key"] == REAL_KEY
    assert described.requests[0]["query"] == [["api-version", API_VERSION]]
    assert [event.target for event in sink.events if event.target] == [
        "model_call:azure-openai.http",
        "model_call:azure-openai.http",
    ]
    record = repr(described.requests) + repr(sink.events)
    assert REAL_KEY not in record and PLACEHOLDER_KEY not in record


def test_the_redaction_withholds_an_api_key_header_and_query_value() -> None:
    shown = withheld(
        {
            "headers": [["api-key", REAL_KEY], ["content-type", "application/json"]],
            "query": [["api-key", REAL_KEY], ["api-version", API_VERSION]],
        }
    )
    assert shown == {
        "headers": [["content-type", "application/json"]],
        "query": [["api-key", WITHHELD], ["api-version", API_VERSION]],
    }


@pytest.mark.parametrize(
    ("origin", "base_url"),
    [
        ("http://vllm.internal:8000", "http://vllm.internal:8000/v1"),
        ("https://api.groq.com", "https://api.groq.com/openai/v1"),
    ],
    ids=["vllm", "groq"],
)
async def test_an_openai_compatible_base_url_is_mediated_on_its_own_origin(
    origin: str, base_url: str
) -> None:
    fake = Fake(COMPLETION)
    app = App.development(audit=None, banner=False, summary=False)
    app.provider("compatible", origins=[origin], transport=fake.transport(), kind="model")

    @app.agent
    async def ask(ctx: Context) -> str:
        client = AsyncOpenAI(
            base_url=base_url, api_key="test-key", http_client=http.client(ctx, "compatible")
        )
        reply = await client.chat.completions.create(model="test-model", messages=PROMPT)
        return str(reply.choices[0].message.content)

    assert await app.arun(ask) == "hello"
    assert str(fake.seen[0].url) == f"{base_url}/chat/completions"


async def test_an_openai_compatible_base_url_outside_the_origins_is_refused() -> None:
    fake = Fake(COMPLETION)
    app = App.development(audit=None, banner=False, summary=False)
    app.provider(
        "compatible", origins=["https://api.groq.com"], transport=fake.transport(), kind="model"
    )

    @app.agent
    async def ask(ctx: Context) -> Any:
        client = AsyncOpenAI(
            base_url="http://vllm.internal:8000/v1",
            api_key="test-key",
            http_client=http.client(ctx, "compatible"),
            max_retries=0,
        )
        return await client.chat.completions.create(model="test-model", messages=PROMPT)

    with pytest.raises(RequestRefused, match="vllm.internal:8000 is not an allowed upstream"):
        await app.arun(ask)
    assert fake.seen == []


def vertex_options(location: str) -> dict[str, Any]:
    return {
        "vertexai": True,
        "project": "test-project",
        "location": location,
        "credentials": UNTYPED_CREDENTIALS(token="vertex-token"),
    }


async def test_gemini_on_vertex_is_mediated_on_the_regional_origin() -> None:
    fake = Fake(GEMINI_REPLY)
    app = App.development(audit=None, banner=False, summary=False)
    app.provider("vertex", origins=[VERTEX], transport=fake.transport(), kind="model")

    @app.agent
    async def ask(ctx: Context) -> str:
        client = gemini_client(ctx, provider="vertex", **vertex_options("us-central1"))
        reply = await client.models.generate_content(model="gemini-test", contents="hi")
        return str(reply.text)

    assert await app.arun(ask) == "hello"
    assert str(fake.seen[0].url) == (
        f"{VERTEX}/v1beta1/projects/test-project/locations/us-central1/"
        "publishers/google/models/gemini-test:generateContent"
    )
    assert fake.seen[0].headers["authorization"] == "Bearer vertex-token"


async def test_gemini_on_vertex_in_a_region_not_registered_is_refused() -> None:
    fake = Fake(GEMINI_REPLY)
    app = App.development(audit=None, banner=False, summary=False)
    app.provider("vertex", origins=[VERTEX], transport=fake.transport(), kind="model")

    @app.agent
    async def ask(ctx: Context) -> Any:
        client = gemini_client(ctx, provider="vertex", **vertex_options("europe-west4"))
        return await client.models.generate_content(model="gemini-test", contents="hi")

    with pytest.raises(RequestRefused, match="europe-west4-aiplatform.googleapis.com is not an"):
        await app.arun(ask)
    assert fake.seen == []
