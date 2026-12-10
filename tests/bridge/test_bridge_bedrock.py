import asyncio
import base64
import io
import json
from typing import Any, cast

import boto3  # type: ignore[import-untyped]
import pytest
from botocore.awsrequest import AWSPreparedRequest, AWSResponse  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from botocore.httpsession import URLLib3Session  # type: ignore[import-untyped]

from bridge_fakes import Inspections, Wiretap, running
from motif.agent.bridge.bedrock_boto import (
    MediatedBoto,
    _described,
    _ReplayedBody,
    _session_send_of,
)
from motif.agent.bridge.contract import HTTP_ACTION, RequestRefused
from motif.agent.core.mediation.kernel import OperationKind

HOST = "bedrock-runtime.us-east-1.amazonaws.com"
MODEL = "anthropic.claude-3-sonnet-20240229-v1:0"
REPLY = {
    "output": {"message": {"role": "assistant", "content": [{"text": "pong"}]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
    "metrics": {"latencyMs": 1},
}


def prepared(body: Any = b'{"messages": []}', **headers: str) -> Any:
    return AWSPreparedRequest(
        "POST",
        f"https://{HOST}/model/m%3A0/converse?trace=on&empty=",
        {"Authorization": "AWS4-HMAC-SHA256 secret", **headers},
        body,
        False,
    )


class Upstream:
    def __init__(self, reply: Any = REPLY, status: int = 200) -> None:
        self.reply, self.status = reply, status
        self.requests: list[Any] = []

    def send(self, request: Any) -> AWSResponse:
        self.requests.append(request)
        return AWSResponse(
            request.url,
            self.status,
            {"content-type": "application/json", "x-amzn-requestid": "rid"},
            _ReplayedBody(json.dumps(self.reply).encode()),
        )


def test_the_description_keeps_bedrock_headers_but_never_credentials() -> None:
    request = prepared(
        **{"X-Amzn-Bedrock-GuardrailIdentifier": "g", "X-Amz-Security-Token": "token"}
    )
    assert _described("tok", request) == {
        "token": "tok",
        "method": "POST",
        "host": HOST,
        "path": "/model/m%3A0/converse",
        "betas": [],
        "headers": ["x-amzn-bedrock-guardrailidentifier"],
        "body": {"messages": []},
        "query": [["trace", "on"], ["empty", ""]],
    }


def test_a_text_body_is_parsed_and_an_empty_body_is_none() -> None:
    assert _described("t", prepared('{"a": "한"}'))["body"] == {"a": "한"}
    assert _described("t", prepared(b""))["body"] is None
    assert _described("t", prepared(None))["body"] is None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (io.BytesIO(b"{}"), "only in-memory request bodies are mediated"),
        (b"{bad", "only JSON request bodies with unique keys"),
        (b'{"a": 1, "a": 1}', "only JSON request bodies with unique keys"),
    ],
)
def test_a_body_that_cannot_be_inspected_is_refused(body: Any, message: str) -> None:
    with pytest.raises(RequestRefused, match=r"^bridge/bedrock_boto.py: body: " + message):
        _described("t", prepared(body))


def test_a_replayed_body_is_read_once() -> None:
    body = _ReplayedBody(b"abc")
    assert list(body.stream()) == [b"abc"]
    assert body.read() == b"abc"
    assert body.read() == b""
    assert list(body.stream()) == []
    closed = _ReplayedBody(b"abc")
    closed.close()
    assert closed.read() == b""


def test_the_upstream_is_the_clients_own_http_session_or_a_new_one() -> None:
    class Session:
        def send(self, request: Any) -> Any:
            return request

    class Endpoint:
        http_session = Session()

    class Client:
        _endpoint = Endpoint()

    send = _session_send_of(Client())
    assert send("x") == "x"
    fallback = cast(Any, _session_send_of(object()))
    assert isinstance(fallback.__self__, URLLib3Session)


def test_a_seam_names_its_route() -> None:
    seam = MediatedBoto("bedrock")
    with pytest.raises(ValueError, match=r"^bridge/bedrock_boto.py: resource: must be non-empty"):
        MediatedBoto("")
    with pytest.raises(RuntimeError, match=r"^bridge/bedrock_boto.py: loop: install must run"):
        seam.install(bedrock_client(), cast(Any, object()))
    assert seam.route == (OperationKind.MODEL_CALL, "bedrock", HTTP_ACTION)


def bedrock_client() -> Any:
    return boto3.client(
        "bedrock-runtime",
        region_name="us-east-1",
        aws_access_key_id="AKIATESTKEY",
        aws_secret_access_key="secret-key-value",
    )


async def test_an_installed_client_is_mediated_inspected_and_replayed() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = MediatedBoto("bedrock", send=upstream.send, inspect=inspections)
    async with running(seam) as ctx:
        client = seam.install(bedrock_client(), ctx)
        reply = await asyncio.to_thread(
            client.converse,
            modelId=MODEL,
            messages=[{"role": "user", "content": [{"text": "?"}]}],
        )
    assert reply["output"]["message"]["content"] == [{"text": "pong"}]
    assert reply["ResponseMetadata"]["HTTPHeaders"]["x-amzn-requestid"] == "rid"
    [described] = inspections.described
    assert described["host"] == HOST
    assert described["path"] == "/model/anthropic.claude-3-sonnet-20240229-v1%3A0/converse"
    assert described["body"] == {"messages": [{"role": "user", "content": [{"text": "?"}]}]}
    assert "secret" not in json.dumps(described)
    [sent] = upstream.requests
    assert sent.headers["Authorization"].startswith(b"AWS4-HMAC-SHA256 Credential=AKIATESTKEY/")
    assert seam._pending == {}


async def test_without_a_send_the_clients_http_session_is_the_upstream() -> None:
    upstream = Upstream()
    seam = MediatedBoto("bedrock")
    client = bedrock_client()
    client._endpoint.http_session = upstream
    async with running(seam) as ctx:
        seam.install(client, ctx)
        await asyncio.to_thread(
            client.converse, modelId=MODEL, messages=[{"role": "user", "content": [{"text": "?"}]}]
        )
    assert len(upstream.requests) == 1


async def test_an_upstream_error_status_reaches_boto_as_a_client_error() -> None:
    upstream = Upstream({"message": "bad model"}, status=400)
    seam = MediatedBoto("bedrock", send=upstream.send)
    async with running(seam) as ctx:
        client = seam.install(bedrock_client(), ctx)
        with pytest.raises(ClientError, match="bad model") as raised:
            await asyncio.to_thread(
                client.converse,
                modelId=MODEL,
                messages=[{"role": "user", "content": [{"text": "?"}]}],
            )
    assert raised.value.response["ResponseMetadata"]["HTTPStatusCode"] == 400
    assert len(upstream.requests) == 1


async def test_an_inspector_refusal_reaches_the_caller_and_never_the_upstream() -> None:
    def refuse(described: Any) -> None:
        raise RequestRefused("test: model: not this one")

    upstream = Upstream()
    seam = MediatedBoto("bedrock", send=upstream.send, inspect=refuse)
    async with running(seam) as ctx:
        client = seam.install(bedrock_client(), ctx)
        with pytest.raises(RequestRefused, match="test: model: not this one"):
            await asyncio.to_thread(
                client.converse,
                modelId=MODEL,
                messages=[{"role": "user", "content": [{"text": "?"}]}],
            )
    assert upstream.requests == []
    assert seam._pending == {}


async def test_calling_boto_on_the_event_loop_thread_is_refused() -> None:
    upstream = Upstream()
    seam = MediatedBoto("bedrock", send=upstream.send)
    async with running(seam) as ctx:
        client = seam.install(bedrock_client(), ctx)
        with pytest.raises(RuntimeError, match=r"^bridge/bedrock_boto.py: thread: "):
            client.converse(modelId=MODEL, messages=[{"role": "user", "content": [{"text": "?"}]}])
    assert upstream.requests == []


def test_install_from_a_thread_with_an_explicit_loop_registers_the_hook() -> None:
    loop = asyncio.new_event_loop()
    try:
        client = bedrock_client()
        seam = MediatedBoto("bedrock", send=Upstream().send)
        assert seam.install(client, cast(Any, object()), loop=loop) is client
    finally:
        loop.close()


async def test_mediate_falls_back_to_the_seam_upstream_and_replays_the_reply() -> None:
    upstream = Upstream({"ok": True})
    seam = MediatedBoto("bedrock", send=upstream.send)
    async with running(seam) as ctx:
        response = await seam._mediate(ctx, prepared())
    assert response.status_code == 200
    assert response.headers["x-amzn-requestid"] == "rid"
    assert json.loads(response.content) == {"ok": True}
    assert len(upstream.requests) == 1


async def test_the_adapter_returns_status_headers_and_body() -> None:
    upstream = Upstream({"ok": True}, status=201)
    seam = MediatedBoto("bedrock", send=upstream.send)
    request = prepared()
    seam._pending["t"] = (request, upstream.send)
    reply = json.loads(await seam.adapter(json.dumps({"token": "t"}).encode(), cast(Any, None)))
    assert reply["status"] == 201
    assert reply["headers"] == [
        ["content-type", "application/json"],
        ["x-amzn-requestid", "rid"],
    ]
    assert json.loads(base64.b64decode(reply["body"])) == {"ok": True}
    assert upstream.requests == [request]
    with pytest.raises(RequestRefused, match="no pending request for this operation"):
        await seam.adapter(json.dumps({"token": "gone"}).encode(), cast(Any, None))


async def test_the_mediated_content_of_one_boto_request_is_the_same_every_time() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = MediatedBoto("bedrock", send=upstream.send, inspect=inspections)
    tap = Wiretap(seam)
    async with running(tap) as ctx:
        for _ in range(2):
            await seam._mediate(ctx, prepared())
    first, second = tap.contents
    assert first == second
    assert "token" not in json.loads(first)
    tokens = [described["token"] for described in inspections.described]
    assert len(set(tokens)) == 2 and all(len(token) == 32 for token in tokens)
    assert len(upstream.requests) == 2
    assert seam._pending == {}
