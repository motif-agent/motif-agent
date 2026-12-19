from collections.abc import AsyncIterator, Callable
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from tystio.agent import App
from tystio.agent.sdk import AuditEvent, Context, SdkError, node_spec_of
from tystio.packs import kosis
from tystio.packs.kosis import data, response, table, transport

KEY = "test-kosis-key-0123456789="
POPULATION = "DT_1B040A3"
ROWS = [
    {
        "ORG_ID": "101",
        "TBL_ID": POPULATION,
        "TBL_NM": "행정구역(시군구)별, 성별 인구수",
        "C1": code,
        "C1_NM": name,
        "C1_OBJ_NM": "행정구역(시군구)별",
        "ITM_ID": "T20",
        "ITM_NM": "총인구수",
        "UNIT_NM": "명",
        "PRD_SE": "Y",
        "PRD_DE": "2020",
        "DT": value,
        "LST_CHN_DE": "2021-01-04",
    }
    for code, name, value in (("00", "전국", "51829136"), ("11", "서울특별시", "9668465"))
]
TABLES = [
    {
        "ORG_ID": "101",
        "ORG_NM": "통계청",
        "TBL_ID": POPULATION,
        "TBL_NM": "행정구역(시군구)별, 성별 인구수",
        "STAT_ID": "1962001",
        "STAT_NM": "주민등록인구현황",
        "STRT_PRD_DE": "2011",
        "END_PRD_DE": "2020",
    }
]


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
        self.app.include(kosis.pack)

        def upstream(request: httpx2.Request) -> httpx2.Response:
            self.sent.append(request)
            return handler(request)

        if register:
            self.app.provider(
                kosis.PROVIDER,
                origins=[kosis.ORIGIN],
                transport=kosis.KeyTransport(KEY, upstream=httpx2.MockTransport(upstream)),
                inspect=self.described.append,
                kind="service",
            )

    def query(self) -> dict[str, list[str]]:
        return parse_qs(self.sent[0].url.query.decode("ascii"))

    def audit_text(self) -> str:
        return repr(self.sink.events)


def test_the_pack_declares_its_blocks() -> None:
    roles = set()
    for found in kosis.pack.declarations.blocks:
        spec = node_spec_of(found)
        assert spec is not None
        roles.add(spec.role)
    assert roles == {"kosis.data.fetch", "kosis.table.fetch"}


async def test_data_is_fetched_through_the_mediated_provider() -> None:
    setup = Setup(answering(ROWS))

    @setup.app.agent
    async def population(ctx: Context) -> tuple[data.Datum, ...]:
        return await kosis.data.fetch(
            ctx,
            "101",
            POPULATION,
            "Y",
            items=["T20"],
            levels=[["00", "11"]],
            start="2020",
            end="2020",
        )

    rows = await setup.app.arun(population)
    assert [(row.classifications[0].name, row.value) for row in rows] == [
        ("전국", Decimal("51829136")),
        ("서울특별시", Decimal("9668465")),
    ]
    sent = setup.sent[0]
    assert (sent.method, sent.url.path) == ("GET", "/openapi/Param/statisticsParameterData.do")
    assert b"objL1=00+11" in sent.url.query
    assert setup.query() == {
        "method": ["getList"],
        "format": ["json"],
        "jsonVD": ["Y"],
        "orgId": ["101"],
        "tblId": [POPULATION],
        "itmId": ["T20"],
        "objL1": ["00 11"],
        "prdSe": ["Y"],
        "startPrdDe": ["2020"],
        "endPrdDe": ["2020"],
        "apiKey": [KEY],
    }
    (described,) = setup.described
    assert "apiKey" not in dict(described["query"])
    assert [event.target for event in setup.sink.events].count("service_call:kosis.http") == 2
    assert KEY not in setup.audit_text()


async def test_tables_are_searched_through_the_mediated_provider() -> None:
    setup = Setup(answering(TABLES))

    @setup.app.agent
    async def search(ctx: Context) -> tuple[table.Table, ...]:
        return await kosis.table.fetch(ctx, "인구", organization="101", count=5)

    (found,) = await setup.app.arun(search)
    assert (found.table, found.survey) == (POPULATION, "주민등록인구현황")
    assert setup.sent[0].url.path == "/openapi/statisticsSearch.do"
    assert setup.query()["searchNm"] == ["인구"]
    assert KEY not in setup.audit_text()


async def test_no_data_gives_an_empty_result() -> None:
    setup = Setup(answering({"err": "30", "errMsg": "데이터가 존재하지 않습니다."}))

    @setup.app.agent
    async def search(ctx: Context) -> tuple[table.Table, ...]:
        return await kosis.table.fetch(ctx, "없는 통계")

    assert await setup.app.arun(search) == ()


@pytest.mark.parametrize(
    ("handler", "status"),
    [
        (answering({"err": "11", "errMsg": "인증KEY의 기간이 만료되었습니다."}), "11"),
        (answering({"err": 31}), "31"),
        (answering([], status=503), "http 503"),
        (lambda request: httpx2.Response(200, content=b"{err:'20'}"), "invalid"),
    ],
)
async def test_refusals_raise_a_response_error_without_the_key(
    handler: Handler, status: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def search(ctx: Context) -> tuple[table.Table, ...]:
        return await kosis.table.fetch(ctx, "인구")

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(search)
    assert raised.value.status == status
    assert KEY not in str(raised.value)
    assert KEY not in setup.audit_text()


async def test_a_bad_query_is_refused_before_any_request() -> None:
    setup = Setup(answering(ROWS))

    @setup.app.agent
    async def wrong(ctx: Context) -> tuple[data.Datum, ...]:
        return await kosis.data.fetch(ctx, "101", POPULATION, "Y", items=["T20"], levels=[])

    with pytest.raises(ValueError, match="levels"):
        await setup.app.arun(wrong)
    assert setup.sent == []


async def test_without_the_provider_the_fix_is_named() -> None:
    setup = Setup(answering(ROWS), register=False)

    @setup.app.agent
    async def search(ctx: Context) -> tuple[table.Table, ...]:
        return await kosis.table.fetch(ctx, "인구")

    with pytest.raises(SdkError, match="app.provider"):
        await setup.app.arun(search)


def test_the_key_comes_from_the_argument_or_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(transport.ENVIRONMENT, raising=False)
    with pytest.raises(ValueError, match="KOSIS_API_KEY"):
        kosis.KeyTransport()
    monkeypatch.setenv(transport.ENVIRONMENT, KEY)
    assert repr(kosis.KeyTransport()) == "KeyTransport(key=<hidden>)"


class Upstream:
    def __init__(self) -> None:
        self.closed = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=[], request=request)

    async def aclose(self) -> None:
        self.closed += 1


async def test_an_injected_upstream_is_borrowed_and_never_closed() -> None:
    upstream = Upstream()
    keyed = kosis.KeyTransport(KEY, upstream=upstream)
    await keyed.handle_async_request(httpx2.Request("GET", f"{kosis.ORIGIN}{data.PATH}"))
    await keyed.aclose()
    assert upstream.closed == 0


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
        (lambda request: httpx2.Response(200, content=b"[" * 200_000), "invalid"),
        (streamed(1024 * 1024, 11), "too large"),
    ],
)
async def test_deep_or_oversized_responses_are_response_errors(
    handler: Handler, status: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def search(ctx: Context) -> tuple[table.Table, ...]:
        return await kosis.table.fetch(ctx, "인구")

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(search)
    assert raised.value.status == status


async def test_an_oversized_response_from_another_transport_is_refused() -> None:
    setup = Setup(answering(ROWS), register=False)
    body = b" " * (transport.MAX_RESPONSE_BYTES + 1)
    setup.app.provider(
        kosis.PROVIDER,
        origins=[kosis.ORIGIN],
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, content=body)),
        kind="service",
    )

    @setup.app.agent
    async def search(ctx: Context) -> tuple[table.Table, ...]:
        return await kosis.table.fetch(ctx, "인구")

    with pytest.raises(response.ResponseError, match="larger than 10485760 bytes"):
        await setup.app.arun(search)


def failing(error: Exception) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return httpx2.MockTransport(handler)


@pytest.mark.parametrize(
    ("raised", "kind", "message"),
    [
        (httpx2.ConnectError(f"refused {KEY}"), httpx2.ConnectError, "refused <hidden>"),
        (KeyError(KEY), RuntimeError, "^packs/kosis/transport.py: upstream: KeyError: '<hidden>'"),
    ],
)
async def test_upstream_errors_are_raised_again_without_the_key(
    raised: Exception, kind: type[Exception], message: str
) -> None:
    keyed = kosis.KeyTransport(KEY, upstream=failing(raised))
    request = httpx2.Request("GET", f"{kosis.ORIGIN}{table.PATH}")
    with pytest.raises(kind, match=message) as caught:
        await keyed.handle_async_request(request)
    assert KEY not in str(caught.value)
    assert (caught.value.__cause__, caught.value.__context__) == (None, None)
