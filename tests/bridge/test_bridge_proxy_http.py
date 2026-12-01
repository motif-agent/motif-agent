import httpx2

from bridge_fakes import Upstream, proxied, raw_exchange, raw_request, seam_for


def with_body(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, content=b"upstream-body")


async def test_a_head_answer_carries_no_body_even_if_the_upstream_sends_one() -> None:
    upstream = Upstream(with_body)
    async with proxied(seam_for(upstream)) as endpoint:
        answer = await raw_exchange(
            endpoint,
            raw_request(endpoint.token, "connection: close", start="HEAD /v1/models HTTP/1.1"),
        )
    head, _, rest = answer.partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200")
    assert b"content-length: 13" in head
    assert rest == b""
    assert [request.method for request in upstream.requests] == ["HEAD"]


async def test_leading_blank_lines_before_a_request_are_ignored() -> None:
    upstream = Upstream(with_body)
    async with proxied(seam_for(upstream)) as endpoint:
        request = raw_request(endpoint.token, "connection: close", start="GET /v1/models HTTP/1.1")
        answer = await raw_exchange(endpoint, b"\r\n\r\n" + request)
    assert answer.startswith(b"HTTP/1.1 200")
    assert answer.endswith(b"upstream-body")


async def test_a_long_run_of_blank_lines_is_still_a_bad_request() -> None:
    upstream = Upstream(with_body)
    async with proxied(seam_for(upstream)) as endpoint:
        request = raw_request(endpoint.token, "connection: close", start="GET /v1/models HTTP/1.1")
        answer = await raw_exchange(endpoint, b"\r\n" * 20 + request)
    assert answer.startswith(b"HTTP/1.1 400")
    assert upstream.requests == []
