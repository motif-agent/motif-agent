import asyncio
import json
import tomllib
from pathlib import Path

import httpx2
import pytest

from tystio.agent.blocks.sql import SqlPolicy
from tystio.agent.blocks.sql.policy import violations
from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.proxy import model_proxy
from tystio.agent.bridge.ruleset import Endpoint, Ruleset
from tystio.agent.bridge.ruleset_json import ruleset_from_json
from tystio.agent.bridge.ruleset_recorder import RuleRecorder
from tystio.agent.bridge.tools import mediated_function
from tystio.agent.bridge.transport import MediatedHttp, _LoopTransports
from tystio.agent.sdk import Runtime, register

ROOT = Path(__file__).resolve().parents[2]
ANTHROPIC = "https://api.anthropic.com"
BEDROCK_DESCRIPTION = {
    "token": "t",
    "method": "POST",
    "host": "bedrock-runtime.us-east-1.amazonaws.com",
    "path": "/model/m/converse",
    "headers": [],
    "body": {"messages": []},
    "query": [],
}


def test_a_ruleset_checks_a_description_without_betas() -> None:
    ruleset = Ruleset((Endpoint("POST", "/model/m/converse", body_keys=frozenset({"messages"})),))
    ruleset.check(BEDROCK_DESCRIPTION)


def test_the_recorder_accepts_a_description_without_betas() -> None:
    recorder = RuleRecorder(allows_everything=True)
    recorder(BEDROCK_DESCRIPTION)


async def test_a_body_with_duplicate_keys_is_refused() -> None:
    seen: list[httpx2.Request] = []

    async def upstream(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={})

    seam = MediatedHttp(
        "llm", origins=[ANTHROPIC], transport=httpx2.MockTransport(upstream), kind="model"
    )
    runtime = Runtime.development(providers=[seam])
    body = b'{"model":"m","tools":[{"type":"code_execution"}],"tools":[]}'
    async with runtime.run("run-1") as ctx:
        async with seam.client(ctx) as client:
            with pytest.raises(RequestRefused, match="unique keys"):
                await client.post(f"{ANTHROPIC}/v1/messages", content=body)
    assert seen == []


def test_the_default_upstream_follows_the_environment_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "http://proxy.internal:3128")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "internal.example")
    transport = _LoopTransports()
    assert transport.choose(httpx2.URL("https://internal.example/x")) is transport.direct
    proxied = transport.choose(httpx2.URL(f"{ANTHROPIC}/v1/messages"))
    assert proxied is not transport.direct
    assert list(transport.proxied) == ["http://proxy.internal:3128"]


@pytest.mark.parametrize(
    "text",
    [
        '{"version": true, "endpoints": []}',
        '{"version": 1.0, "endpoints": []}',
        '{"version": 1, "endpoints": [{"method": "GET", "path": "v1/x"}]}',
        '{"version": 1, "endpoints": [{"method": "GET", "path": "/a", "path": "/b"}]}',
        "[" * 100_000,
    ],
)
def test_a_malformed_ruleset_is_a_value_error(text: str) -> None:
    with pytest.raises(ValueError, match=r"^bridge/ruleset(_json)?\.py: "):
        ruleset_from_json(text)


async def test_the_proxy_closes_an_idle_connection_without_a_response() -> None:
    async def upstream(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"ok": True})

    seam = MediatedHttp(
        "llm", origins=[ANTHROPIC], transport=httpx2.MockTransport(upstream), kind="model"
    )
    runtime = Runtime.development(providers=[seam])
    async with runtime.run("run-1") as ctx:
        async with model_proxy(seam, ctx, api_key="k", read_timeout=0.1) as endpoint:
            host, port = endpoint.base_url.removeprefix("http://").split(":")
            reader, writer = await asyncio.open_connection(host, int(port))
            assert await asyncio.wait_for(reader.read(), 2) == b""
            writer.close()


async def test_two_mediated_functions_in_one_run_do_not_reuse_effect_ids() -> None:
    @register("mail", "send")
    async def send(to: str) -> dict[str, str]:
        return {"to": to}

    runtime = Runtime.development(registered=[send])
    async with runtime.run("run-1") as ctx:
        first = mediated_function(ctx, send)
        second = mediated_function(ctx, send)
        assert json.loads(await first(to="a")) == {"to": "a"}
        assert json.loads(await second(to="b")) == {"to": "b"}


@pytest.mark.parametrize(
    "trailing", ["REVERT", "SETUSER", "THROW", "RETURN", "RAISERROR('a', 1, 1)", "PRINT('x')"]
)
def test_a_trailing_tsql_statement_is_refused(trailing: str) -> None:
    policy = SqlPolicy(frozenset({"t"}), dialect="tsql")
    assert violations(f"SELECT TOP 1 id FROM t {trailing}", policy)


def test_other_dialects_keep_columns_named_like_tsql_keywords() -> None:
    policy = SqlPolicy(frozenset({"t"}), dialect="postgres")
    assert violations("SELECT open, close FROM t", policy) == ()


def test_every_extra_that_uses_the_http_bridge_declares_httpx2() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras = project["project"]["optional-dependencies"]
    for name in (
        "anthropic",
        "openai",
        "openai-agents",
        "pydantic-ai",
        "claude-agent-sdk",
        "gemini",
        "mistral",
        "cohere",
        "ollama",
    ):
        assert any(spec.startswith("httpx2") for spec in extras[name]), name


def test_the_default_upstream_accepts_a_proxy_without_a_scheme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "proxy.corp.example:3128")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "10.0.0.0/8,bücher.example")
    transport = _LoopTransports()
    assert transport.choose(httpx2.URL("https://10.1.2.3/x")) is transport.direct
    assert transport.choose(httpx2.URL("https://xn--bcher-kva.example/")) is transport.direct
    assert transport.choose(httpx2.URL(f"{ANTHROPIC}/v1/messages")) is not transport.direct
    assert list(transport.proxied) == ["http://proxy.corp.example:3128"]
