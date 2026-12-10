from collections.abc import AsyncIterator, Callable
from datetime import date
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from motif.agent import App
from motif.agent.core.digest import strict_json
from motif.agent.sdk import AuditEvent, Context, SdkError, node_spec_of
from motif.packs import business
from motif.packs.business import authenticity, response, status, transport

KEY = "test+business/key=="
ACTIVE = "1234567891"
UNKNOWN = "1010000002"
STATUSES: dict[str, Any] = {
    "request_cnt": 2,
    "match_cnt": 1,
    "status_code": "OK",
    "data": [
        {
            "b_no": ACTIVE,
            "b_stt": "계속사업자",
            "b_stt_cd": "01",
            "tax_type": "부가가치세 일반과세자",
            "tax_type_cd": "01",
            "end_dt": "",
            "utcc_yn": "N",
            "tax_type_change_dt": "",
            "invoice_apply_dt": "",
        },
        {
            "b_no": UNKNOWN,
            "b_stt": "",
            "b_stt_cd": "",
            "tax_type": "국세청에 등록되지 않은 사업자등록번호입니다.",
            "tax_type_cd": "",
            "end_dt": "",
            "utcc_yn": "",
            "tax_type_change_dt": "",
            "invoice_apply_dt": "",
        },
    ],
}
VERDICTS = {
    "request_cnt": 1,
    "valid_cnt": 1,
    "status_code": "OK",
    "data": [
        {
            "b_no": ACTIVE,
            "valid": "01",
            "request_param": {"b_no": ACTIVE, "start_dt": "20200102", "p_nm": "홍길동"},
            "status": STATUSES["data"][0],
        }
    ],
}


class Sink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)


Handler = Callable[[httpx2.Request], httpx2.Response]


def answering(payload: Any, status: int = 200) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=payload)

    return handler


class Setup:
    def __init__(self, handler: Handler, *, register: bool = True) -> None:
        self.sent: list[httpx2.Request] = []
        self.described: list[dict[str, Any]] = []
        self.sink = Sink()
        self.app = App.development(audit=self.sink, banner=False, summary=False, trace=False)
        self.app.include(business.pack)

        def upstream(request: httpx2.Request) -> httpx2.Response:
            self.sent.append(request)
            return handler(request)

        if register:
            self.app.provider(
                business.PROVIDER,
                origins=[business.ORIGIN],
                transport=business.KeyTransport(KEY, upstream=httpx2.MockTransport(upstream)),
                inspect=self.described.append,
                kind="service",
            )

    def body(self) -> Any:
        return strict_json(self.sent[0].content)

    def audit_text(self) -> str:
        return repr(self.sink.events)


def test_the_pack_declares_its_blocks() -> None:
    roles = set()
    for found in business.pack.declarations.blocks:
        spec = node_spec_of(found)
        assert spec is not None
        roles.add(spec.role)
    assert roles == {"business.authenticity.fetch", "business.status.fetch"}


async def test_status_is_fetched_with_a_json_body_through_the_mediated_provider() -> None:
    setup = Setup(answering(STATUSES))

    @setup.app.agent
    async def lookup(ctx: Context) -> tuple[status.Status, ...]:
        return await business.status.fetch(ctx, ["123-45-67891", UNKNOWN])

    active, unknown = await setup.app.arun(lookup)
    assert (active.state, active.tax_type, active.registered) == (status.State.ACTIVE, "01", True)
    assert (unknown.registered, unknown.state, unknown.tax_type_name) == (False, None, None)
    sent = setup.sent[0]
    assert (sent.method, sent.url.path) == ("POST", "/api/nts-businessman/v1/status")
    assert parse_qs(sent.url.query.decode("ascii")) == {"serviceKey": [KEY]}
    assert setup.body() == {"b_no": [ACTIVE, UNKNOWN]}
    (described,) = setup.described
    assert "serviceKey" not in dict(described["query"])
    assert [event.target for event in setup.sink.events].count("service_call:business.http") == 2
    assert KEY not in setup.audit_text()


async def test_authenticity_is_fetched_with_the_details_to_match() -> None:
    setup = Setup(answering(VERDICTS))

    @setup.app.agent
    async def check(ctx: Context) -> tuple[authenticity.Authenticity, ...]:
        claimed = authenticity.Registration(ACTIVE, date(2020, 1, 2), "홍길동")
        return await business.authenticity.fetch(ctx, [claimed])

    (verdict,) = await setup.app.arun(check)
    assert verdict.valid is True
    assert verdict.status is not None and verdict.status.state is status.State.ACTIVE
    assert setup.sent[0].url.path == "/api/nts-businessman/v1/validate"
    assert setup.body()["businesses"][0]["start_dt"] == "20200102"
    assert KEY not in setup.audit_text()


async def test_a_wrong_check_digit_is_refused_before_any_request() -> None:
    setup = Setup(answering(STATUSES))

    @setup.app.agent
    async def lookup(ctx: Context) -> tuple[status.Status, ...]:
        return await business.status.fetch(ctx, ["1234567890"])

    with pytest.raises(ValueError, match="check digit does not match"):
        await setup.app.arun(lookup)
    assert setup.sent == []


@pytest.mark.parametrize(
    ("handler", "status_code", "message"),
    [
        (answering({"status_code": "BAD_JSON_REQUEST"}, status=400), "http 400", "BAD_JSON"),
        (answering({"status_code": "TOO_LARGE_REQUEST"}, status=413), "http 413", "TOO_LARGE"),
        (answering({"code": -4, "msg": "등록되지 않은 인증키"}, status=401), "http 401", "did not"),
        (answering({"status_code": "bad code"}, status=500), "http 500", "did not answer 200"),
        (lambda request: httpx2.Response(502, content=b"<html>"), "http 502", "did not answer"),
        (answering({"status_code": "INTERNAL_ERROR", "data": []}), "INTERNAL_ERROR", "refused"),
        (lambda request: httpx2.Response(200, content=b"<html>"), "invalid", "not JSON"),
    ],
)
async def test_refusals_raise_a_response_error_without_the_key(
    handler: Handler, status_code: str, message: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def lookup(ctx: Context) -> tuple[status.Status, ...]:
        return await business.status.fetch(ctx, [ACTIVE])

    with pytest.raises(response.ResponseError, match=message) as raised:
        await setup.app.arun(lookup)
    assert raised.value.status == status_code
    assert KEY not in str(raised.value)
    assert KEY not in setup.audit_text()


async def test_without_the_provider_the_fix_is_named() -> None:
    setup = Setup(answering(STATUSES), register=False)

    @setup.app.agent
    async def lookup(ctx: Context) -> tuple[status.Status, ...]:
        return await business.status.fetch(ctx, [ACTIVE])

    with pytest.raises(SdkError, match="app.provider"):
        await setup.app.arun(lookup)


def test_the_key_comes_from_the_argument_or_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(transport.ENVIRONMENT, raising=False)
    with pytest.raises(ValueError, match="DATA_GO_KR_SERVICE_KEY"):
        business.KeyTransport()
    with pytest.raises(ValueError, match="key="):
        business.KeyTransport(" ")
    with pytest.raises(ValueError, match="decoded service key") as raised:
        business.KeyTransport("abc%2Bdef%3D%3D")
    assert "abc" not in str(raised.value)
    monkeypatch.setenv(transport.ENVIRONMENT, f" {KEY} ")
    assert repr(business.KeyTransport()) == "KeyTransport(key=<hidden>)"


async def test_the_key_is_sent_encoded_once() -> None:
    sent: list[httpx2.Request] = []

    def upstream(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={})

    keyed = business.KeyTransport(KEY, upstream=httpx2.MockTransport(upstream))
    request = httpx2.Request("POST", f"{business.ORIGIN}{status.PATH}", json={"b_no": [ACTIVE]})
    await keyed.handle_async_request(request)
    assert b"serviceKey=test%2Bbusiness%2Fkey%3D%3D" in sent[0].url.query
    assert sent[0].content == request.content
    await keyed.aclose()


def streamed(size: int, count: int) -> Handler:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(count):
            yield b" " * size

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=chunks())

    return handler


async def test_an_oversized_response_is_a_response_error() -> None:
    setup = Setup(streamed(1024 * 1024, 11))

    @setup.app.agent
    async def lookup(ctx: Context) -> tuple[status.Status, ...]:
        return await business.status.fetch(ctx, [ACTIVE])

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(lookup)
    assert raised.value.status == "too large"


async def test_an_oversized_response_from_another_transport_is_refused() -> None:
    setup = Setup(answering(STATUSES), register=False)
    body = b" " * (transport.MAX_RESPONSE_BYTES + 1)
    setup.app.provider(
        business.PROVIDER,
        origins=[business.ORIGIN],
        transport=httpx2.MockTransport(lambda request: httpx2.Response(400, content=body)),
        kind="service",
    )

    @setup.app.agent
    async def lookup(ctx: Context) -> tuple[status.Status, ...]:
        return await business.status.fetch(ctx, [ACTIVE])

    with pytest.raises(response.ResponseError, match="larger than 10485760 bytes"):
        await setup.app.arun(lookup)


def failing(error: Exception) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return httpx2.MockTransport(handler)


@pytest.mark.parametrize(
    ("raised", "kind", "message"),
    [
        (httpx2.ConnectError(f"refused {KEY}"), httpx2.ConnectError, "refused <hidden>"),
        (
            KeyError(KEY),
            RuntimeError,
            "^packs/business/transport.py: upstream: KeyError: '<hidden>'",
        ),
    ],
)
async def test_upstream_errors_are_raised_again_without_the_key(
    raised: Exception, kind: type[Exception], message: str
) -> None:
    keyed = business.KeyTransport(KEY, upstream=failing(raised))
    request = httpx2.Request("POST", f"{business.ORIGIN}{status.PATH}")
    with pytest.raises(kind, match=message) as caught:
        await keyed.handle_async_request(request)
    assert KEY not in str(caught.value)
    assert (caught.value.__cause__, caught.value.__context__) == (None, None)
