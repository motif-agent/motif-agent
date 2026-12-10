from typing import Any

import httpx
import httpx2
import pytest

from bridge_fakes import API, Inspections, Upstream, running, seam_for
from motif.agent.bridge.contract import RequestRefused
from motif.agent.bridge.transport import CredentialTransport, MediatedHttp, ResponseTooLarge
from motif.agent.bridge.transport_httpx import httpx_transport


@pytest.mark.parametrize(
    "extensions",
    [
        {"target": b"/v1/organizations/api_keys?admin=1"},
        {"sni_hostname": "other.example"},
        {"trace": print},
    ],
)
async def test_an_extension_that_changes_the_wire_request_is_not_forwarded(
    extensions: dict[str, Any],
) -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    async with running(seam) as ctx:
        async with seam.client(ctx, timeout=5) as client:
            await client.post(f"{API}/v1/messages", json={}, extensions=extensions)
    [sent] = upstream.requests
    assert set(sent.extensions) == {"timeout"}
    assert sent.extensions["timeout"]["read"] == 5
    assert sent.url.raw_path == b"/v1/messages"
    assert inspections.described[0]["path"] == "/v1/messages"


async def test_the_host_header_sent_is_the_authority_that_was_inspected() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            await client.post(
                f"{API}/v1/messages", json={}, headers={"Host": "admin.internal", "x-kept": "1"}
            )
    [sent] = upstream.requests
    assert sent.headers.get_list("host") == ["api.anthropic.com"]
    assert sent.headers["x-kept"] == "1"
    assert inspections.described[0]["origin"] == "https://api.anthropic.com:443"


@pytest.mark.parametrize("name", ["X-HTTP-Method-Override", "x-http-method", "X-Method-Override"])
@pytest.mark.parametrize("inspected", [True, False])
async def test_a_header_that_overrides_the_method_is_refused(name: str, inspected: bool) -> None:
    upstream = Upstream()
    seam = seam_for(upstream, inspect=Inspections() if inspected else None)
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            with pytest.raises(
                RequestRefused,
                match=rf"^bridge/transport.py: headers: \['{name.lower()}'\] would change the ",
            ):
                await client.post(f"{API}/v1/messages", json={}, headers={name: "DELETE"})
    assert upstream.requests == []


async def test_the_httpx_bridge_cannot_carry_a_target_or_host_past_inspection() -> None:
    upstream = Upstream()
    seam = seam_for(upstream, inspect=Inspections())
    async with running(seam) as ctx:
        async with httpx.AsyncClient(transport=httpx_transport(seam, ctx)) as client:
            await client.post(
                f"{API}/v1/messages",
                json={},
                headers={"Host": "admin.internal"},
                extensions={"target": b"/v1/organizations/api_keys"},
            )
    [sent] = upstream.requests
    assert "target" not in sent.extensions
    assert sent.headers.get_list("host") == ["api.anthropic.com"]


async def test_the_credential_transport_forwards_only_the_timeout_extension() -> None:
    sent: list[httpx2.Request] = []

    def upstream(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200)

    keyed = CredentialTransport(key="k", query="k", upstream=httpx2.MockTransport(upstream))
    await keyed.handle_async_request(
        httpx2.Request(
            "GET",
            "https://api.example.test/v1/items",
            extensions={"target": b"/admin", "timeout": {"read": 3.0}},
        )
    )
    assert sent[0].extensions == {"timeout": {"read": 3.0}}


def too_long(declared: bool) -> Upstream:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if declared:
            return httpx2.Response(200, headers={"content-length": "9"}, content=b"")
        return httpx2.Response(200, content=b"123456789")

    return Upstream(answer)


@pytest.mark.parametrize("declared", [True, False])
async def test_a_mediated_reply_over_the_limit_is_refused(declared: bool) -> None:
    seam = MediatedHttp(
        "llm", origins=[API], transport=too_long(declared).transport(), kind="model", max_bytes=8
    )
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            with pytest.raises(
                ResponseTooLarge, match=r"^bridge/transport.py: response: larger than 8 bytes$"
            ):
                await client.get(f"{API}/v1/models")


async def test_a_mediated_reply_at_the_limit_is_passed_on() -> None:
    seam = MediatedHttp(
        "llm", origins=[API], transport=too_long(False).transport(), kind="model", max_bytes=9
    )
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            reply = await client.get(f"{API}/v1/models")
    assert reply.content == b"123456789"


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_the_mediated_reply_limit_is_checked_when_made(limit: Any) -> None:
    with pytest.raises(ValueError, match=r"^bridge/transport.py: max_bytes: must be a positive"):
        MediatedHttp("llm", origins=[API], kind="model", max_bytes=limit)
