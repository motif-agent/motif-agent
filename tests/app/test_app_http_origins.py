from typing import Any

import httpx2
import pytest

from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.proxy import model_proxy
from tystio.agent.bridge.transport import MediatedHttp
from tystio.agent.sdk import Runtime

ANTHROPIC = "https://api.anthropic.com"


def recording_seam(origins: list[str]) -> tuple[MediatedHttp, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []

    async def upstream(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"ok": True})

    seam = MediatedHttp(
        "llm", origins=origins, transport=httpx2.MockTransport(upstream), kind="model"
    )
    return seam, seen


async def post(seam: MediatedHttp, url: str, **options: Any) -> httpx2.Response:
    runtime = Runtime.development(providers=[seam])
    async with runtime.run("run-1") as ctx:
        async with seam.client(ctx) as client:
            return await client.post(url, json={"model": "m"}, **options)


async def test_a_request_to_an_allowed_origin_is_forwarded() -> None:
    seam, seen = recording_seam([ANTHROPIC])
    response = await post(seam, f"{ANTHROPIC}/v1/messages")
    assert response.status_code == 200
    assert [str(request.url) for request in seen] == [f"{ANTHROPIC}/v1/messages"]


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/v1/messages",
        "http://api.anthropic.com/v1/messages",
        "https://api.anthropic.com:8443/v1/messages",
        "http://169.254.169.254/v1/messages",
    ],
)
async def test_a_request_to_any_other_origin_is_refused_before_it_is_sent(url: str) -> None:
    seam, seen = recording_seam([ANTHROPIC])
    with pytest.raises(RequestRefused, match="origin"):
        await post(seam, url, headers={"x-api-key": "secret"})
    assert seen == []


def test_the_default_port_is_part_of_the_same_origin() -> None:
    seam, _ = recording_seam(["https://API.anthropic.com:443/"])
    assert seam.allows(f"{ANTHROPIC}/v1/messages")
    assert not seam.allows("https://api.anthropic.com.evil.example/v1/messages")


@pytest.mark.parametrize(
    "origins",
    [[], "https://api.anthropic.com", ["https://api.anthropic.com/v1"], ["ftp://host"]],
)
def test_the_seam_requires_well_formed_origins(origins: Any) -> None:
    with pytest.raises(ValueError, match="origin"):
        MediatedHttp("llm", origins=origins, kind="model")


async def test_the_proxy_refuses_an_upstream_outside_the_seam_origins() -> None:
    seam, _ = recording_seam([ANTHROPIC])
    runtime = Runtime.development(providers=[seam])
    async with runtime.run("run-1") as ctx:
        with pytest.raises(ValueError, match="upstream"):
            async with model_proxy(seam, ctx, api_key="k", upstream="https://evil.example"):
                pass
