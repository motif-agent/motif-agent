import gzip
import inspect
import json
from collections.abc import AsyncIterator, Callable
from decimal import Decimal
from typing import Any, cast
from urllib.parse import parse_qs

import httpx2
import pytest

from motif.agent import App
from motif.agent.sdk import AuditEvent, Context, SdkError, node_spec_of
from motif.packs import dart
from motif.packs.dart import filing, response, statement, transport

KEY = "test-opendart-key-0123456789"
SAMSUNG = "00126380"
FILINGS = {
    "status": "000",
    "message": "정상",
    "page_no": 1,
    "page_count": 100,
    "total_count": 1,
    "total_page": 1,
    "list": [
        {
            "corp_code": SAMSUNG,
            "corp_name": "삼성전자",
            "stock_code": "005930",
            "corp_cls": "Y",
            "report_nm": "분기보고서 (2024.03)",
            "rcept_no": "20240516001421",
            "flr_nm": "삼성전자",
            "rcept_dt": "20240516",
            "rm": "",
        }
    ],
}
ACCOUNTS = {
    "status": "000",
    "message": "정상",
    "list": [
        {
            "rcept_no": "20240312000736",
            "bsns_year": "2023",
            "reprt_code": "11011",
            "account_nm": "매출액",
            "fs_div": division,
            "sj_div": "IS",
            "thstrm_nm": "제 55 기",
            "thstrm_amount": amount,
            "frmtrm_nm": "제 54 기",
            "frmtrm_amount": "-",
            "ord": "19",
            "currency": "KRW",
        }
        for division, amount in (("CFS", "258,935,494,000,000"), ("OFS", "170,374,090,000,000"))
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
        self.app.include(dart.pack)

        def upstream(request: httpx2.Request) -> httpx2.Response:
            self.sent.append(request)
            return handler(request)

        if register:
            self.app.provider(
                dart.PROVIDER,
                origins=[dart.ORIGIN],
                transport=dart.KeyTransport(KEY, upstream=httpx2.MockTransport(upstream)),
                inspect=self.described.append,
                kind="service",
            )

    def query(self) -> dict[str, list[str]]:
        return parse_qs(self.sent[0].url.query.decode("ascii"))

    def audit_text(self) -> str:
        return repr(self.sink.events)

    def targets(self) -> list[str | None]:
        return [event.target for event in self.sink.events]


def test_the_pack_declares_its_metadata_and_blocks() -> None:
    assert (dart.pack.name, dart.pack.group, dart.pack.license) == (
        "dart",
        "integration",
        "Apache-2.0",
    )
    roles = set()
    for found in dart.pack.declarations.blocks:
        spec = node_spec_of(found)
        assert spec is not None
        roles.add(spec.role)
    assert roles == {"dart.filing.fetch", "dart.statement.fetch"}
    assert dart.pack.declarations.tools == []


async def test_filings_are_fetched_through_the_mediated_provider() -> None:
    setup = Setup(answering(FILINGS))

    @setup.app.agent
    async def recent(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240630", kind="A", count=50)

    page = await setup.app.arun(recent)
    assert [found.report_name for found in page.filings] == ["분기보고서 (2024.03)"]
    assert page.total_count == 1
    sent = setup.sent[0]
    assert (sent.method, sent.url.path) == ("GET", "/api/list.json")
    assert setup.query() == {
        "corp_code": [SAMSUNG],
        "bgn_de": ["20240101"],
        "end_de": ["20240630"],
        "page_no": ["1"],
        "page_count": ["50"],
        "pblntf_ty": ["A"],
        "crtfc_key": [KEY],
    }
    (described,) = setup.described
    assert described["path"] == "/api/list.json"
    assert "crtfc_key" not in dict(described["query"])
    assert setup.targets().count("service_call:dart.http") == 2
    roles = [event.attributes.get("role") for event in setup.sink.events]
    assert roles.count("dart.filing.fetch") == 2
    assert KEY not in setup.audit_text()


async def test_statement_accounts_are_fetched_for_one_division() -> None:
    setup = Setup(answering(ACCOUNTS))

    @setup.app.agent
    async def revenue(ctx: Context) -> tuple[statement.Account, ...]:
        return await dart.statement.fetch(ctx, SAMSUNG, 2023, "11011", division="OFS")

    (account,) = await setup.app.arun(revenue)
    assert (account.name, account.division, account.current, account.previous) == (
        "매출액",
        "OFS",
        Decimal("170374090000000"),
        None,
    )
    assert setup.sent[0].url.path == "/api/fnlttSinglAcnt.json"
    assert setup.query() == {
        "corp_code": [SAMSUNG],
        "bsns_year": ["2023"],
        "reprt_code": ["11011"],
        "crtfc_key": [KEY],
    }
    assert "service_call:dart.http" in setup.targets()
    assert KEY not in setup.audit_text()


async def test_no_data_gives_an_empty_result() -> None:
    setup = Setup(answering({"status": "013", "message": "조회된 데이타가 없습니다."}))

    @setup.app.agent
    async def both(ctx: Context) -> tuple[filing.FilingPage, tuple[statement.Account, ...]]:
        page = await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131")
        accounts = await dart.statement.fetch(ctx, SAMSUNG, "2023", "11013")
        return page, accounts

    page, accounts = await setup.app.arun(both)
    assert (page.filings, accounts) == ((), ())
    assert len(setup.sent) == 2


@pytest.mark.parametrize(
    ("handler", "status"),
    [
        (answering({"status": "020", "message": "요청 제한을 초과하였습니다."}), "020"),
        (answering({"status": "010", "message": "등록되지 않은 키입니다."}), "010"),
        (answering({"status": "000"}, status=500), "http 500"),
        (lambda request: httpx2.Response(200, content=b"<html>maintenance</html>"), "invalid"),
    ],
)
async def test_refusals_raise_a_response_error_without_the_key(
    handler: Handler, status: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def recent(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131")

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(recent)
    assert raised.value.status == status
    assert KEY not in str(raised.value)
    assert KEY not in setup.audit_text()
    assert "block.failed" in [str(event.event_type) for event in setup.sink.events]


async def test_a_bad_query_is_refused_before_any_request() -> None:
    setup = Setup(answering(ACCOUNTS))

    @setup.app.agent
    async def wrong(ctx: Context) -> tuple[statement.Account, ...]:
        return await dart.statement.fetch(ctx, SAMSUNG, 2023, "11011", division=cast(Any, "XFS"))

    with pytest.raises(ValueError, match="division"):
        await setup.app.arun(wrong)
    assert setup.sent == []


async def test_without_the_provider_the_fix_is_named() -> None:
    setup = Setup(answering(FILINGS), register=False)

    @setup.app.agent
    async def recent(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131")

    with pytest.raises(SdkError, match="app.provider"):
        await setup.app.arun(recent)


async def test_another_provider_name_must_be_registered() -> None:
    setup = Setup(answering(FILINGS))

    @setup.app.agent
    async def stray(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131", provider="other")

    with pytest.raises(SdkError, match="'other' is not registered"):
        await setup.app.arun(stray)


def test_the_key_comes_from_the_argument_or_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(transport.ENVIRONMENT, raising=False)
    with pytest.raises(ValueError, match="DART_API_KEY"):
        dart.KeyTransport()
    with pytest.raises(ValueError, match="key="):
        dart.KeyTransport("  ")
    monkeypatch.setenv(transport.ENVIRONMENT, f" {KEY} ")
    keyed = dart.KeyTransport()
    assert KEY not in repr(keyed)
    assert repr(keyed) == "KeyTransport(key=<hidden>)"


async def test_the_key_from_the_environment_is_sent() -> None:
    sent: list[httpx2.Request] = []

    def upstream(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={})

    keyed = dart.KeyTransport(KEY, upstream=httpx2.MockTransport(upstream))
    request = httpx2.Request("GET", f"{dart.ORIGIN}/api/list.json?corp_code={SAMSUNG}")
    await keyed.handle_async_request(request)
    assert parse_qs(sent[0].url.query.decode())["crtfc_key"] == [KEY]
    assert "crtfc_key" not in str(request.url)


class Upstream:
    def __init__(self) -> None:
        self.closed = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={}, request=request)

    async def aclose(self) -> None:
        self.closed += 1


async def test_the_default_upstream_is_owned_and_closed_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from motif.agent.packkit import CredentialTransport

    bridge = inspect.getmodule(CredentialTransport)

    made: list[Upstream] = []

    def environment() -> Upstream:
        made.append(Upstream())
        return made[-1]

    monkeypatch.setattr(bridge, "EnvironmentTransport", environment)
    keyed = dart.KeyTransport(KEY)
    await keyed.handle_async_request(httpx2.Request("GET", f"{dart.ORIGIN}/api/list.json"))
    await keyed.handle_async_request(httpx2.Request("GET", f"{dart.ORIGIN}/api/list.json"))
    assert len(made) == 1
    await keyed.aclose()
    await keyed.aclose()
    assert made[0].closed == 1


async def test_an_injected_upstream_is_borrowed_and_never_closed() -> None:
    upstream = Upstream()
    keyed = dart.KeyTransport(KEY, upstream=upstream)
    await keyed.aclose()
    assert upstream.closed == 0


def sized(content: bytes, **headers: str) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=content, headers=headers)

    return handler


def streamed(size: int, count: int) -> Handler:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(count):
            yield b" " * size

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=chunks())

    return handler


@pytest.mark.parametrize(
    ("handler", "status"),
    [
        (sized(b"[" * 200_000), "invalid"),
        (sized(b" " * (transport.MAX_RESPONSE_BYTES + 1)), "too large"),
        (sized(b"{}", **{"content-length": str(10**12)}), "too large"),
        (sized(b"{}", **{"content-length": "9" * 5000}), "too large"),
        (streamed(1024 * 1024, 11), "too large"),
    ],
)
async def test_deep_or_oversized_responses_are_response_errors(
    handler: Handler, status: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def recent(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131")

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(recent)
    assert raised.value.status == status
    assert KEY not in str(raised.value)


async def test_an_oversized_response_from_another_transport_is_refused() -> None:
    setup = Setup(answering(FILINGS), register=False)
    setup.app.provider(
        dart.PROVIDER,
        origins=[dart.ORIGIN],
        transport=httpx2.MockTransport(sized(b" " * (transport.MAX_RESPONSE_BYTES + 1))),
        kind="service",
    )

    @setup.app.agent
    async def recent(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131")

    with pytest.raises(response.ResponseError, match="larger than 10485760 bytes") as raised:
        await setup.app.arun(recent)
    assert raised.value.status == "too large"


async def test_a_compressed_response_is_passed_on_decoded() -> None:
    body = gzip.compress(json.dumps(FILINGS).encode("utf-8"))
    setup = Setup(sized(body, **{"content-encoding": "gzip"}))

    @setup.app.agent
    async def recent(ctx: Context) -> filing.FilingPage:
        return await dart.filing.fetch(ctx, SAMSUNG, "20240101", "20240131")

    page = await setup.app.arun(recent)
    assert page.total_count == 1


def failing(error: Exception) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return httpx2.MockTransport(handler)


@pytest.mark.parametrize(
    ("raised", "kind", "message"),
    [
        (httpx2.ConnectError(f"refused {KEY} and {KEY}"), httpx2.ConnectError, "refused <hidden>"),
        (httpx2.ReadTimeout(f"crtfc_key={KEY}"), httpx2.ReadTimeout, "crtfc_key=<hidden>"),
        (ValueError(f"bad {KEY}"), ValueError, "bad <hidden>"),
        (KeyError(KEY), RuntimeError, "^packs/dart/transport.py: upstream: KeyError: '<hidden>'"),
    ],
)
async def test_upstream_errors_are_raised_again_without_the_key(
    raised: Exception, kind: type[Exception], message: str
) -> None:
    keyed = dart.KeyTransport(KEY, upstream=failing(raised))
    request = httpx2.Request("GET", f"{dart.ORIGIN}/api/list.json")
    with pytest.raises(kind, match=message) as caught:
        await keyed.handle_async_request(request)
    assert caught.value is not raised
    assert KEY not in str(caught.value)
    assert (caught.value.__cause__, caught.value.__context__) == (None, None)
    if isinstance(caught.value, httpx2.RequestError):
        with pytest.raises(RuntimeError):
            caught.value.request  # noqa: B018
