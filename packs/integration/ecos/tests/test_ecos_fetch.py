from collections.abc import AsyncIterator, Callable
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from tystio.agent import App
from tystio.agent.sdk import AuditEvent, Context, SdkError, node_spec_of
from tystio.packs import ecos
from tystio.packs.ecos import indicator, response, series, transport

KEY = "TESTECOSKEY0123456789"
SERIES = {
    "StatisticSearch": {
        "list_total_count": 2,
        "row": [
            {
                "STAT_CODE": "722Y001",
                "STAT_NAME": "1.3.1. 한국은행 기준금리 및 여수신금리",
                "ITEM_CODE1": "0101000",
                "ITEM_NAME1": "한국은행 기준금리",
                "ITEM_CODE2": None,
                "ITEM_NAME2": None,
                "UNIT_NAME": "연%",
                "WGT": None,
                "TIME": period,
                "DATA_VALUE": value,
            }
            for period, value in (("202301", "3.5"), ("202302", "3.5"))
        ],
    }
}
INDICATORS = {
    "KeyStatisticList": {
        "list_total_count": 1,
        "row": [
            {
                "CLASS_NAME": "시장금리",
                "KEYSTAT_NAME": "한국은행 기준금리",
                "DATA_VALUE": "3.5",
                "CYCLE": "20230301",
                "UNIT_NAME": "%",
            }
        ],
    }
}
TABLES = {
    "StatisticTableList": {
        "list_total_count": 1,
        "row": [
            {
                "P_STAT_CODE": "0000000001",
                "STAT_CODE": "722Y001",
                "STAT_NAME": "1.3.1. 한국은행 기준금리 및 여수신금리",
                "CYCLE": "M",
                "SRCH_YN": "Y",
                "ORG_NAME": "한국은행",
            }
        ],
    }
}
ITEMS = {
    "StatisticItemList": {
        "list_total_count": 1,
        "row": [
            {
                "STAT_CODE": "722Y001",
                "STAT_NAME": "1.3.1. 한국은행 기준금리 및 여수신금리",
                "GRP_CODE": "Group1",
                "GRP_NAME": "계정항목",
                "ITEM_CODE": "0101000",
                "ITEM_NAME": "한국은행 기준금리",
                "P_ITEM_CODE": None,
                "P_ITEM_NAME": None,
                "CYCLE": "M",
                "START_TIME": "199905",
                "END_TIME": "202302",
                "DATA_CNT": 286,
                "UNIT_NAME": "연%",
                "WEIGHT": None,
            }
        ],
    }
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
        self.app.include(ecos.pack)

        def upstream(request: httpx2.Request) -> httpx2.Response:
            self.sent.append(request)
            return handler(request)

        if register:
            self.app.provider(
                ecos.PROVIDER,
                origins=[ecos.ORIGIN],
                transport=ecos.KeyTransport(KEY, upstream=httpx2.MockTransport(upstream)),
                inspect=self.described.append,
                kind="service",
            )

    def audit_text(self) -> str:
        return repr(self.sink.events)

    def targets(self) -> list[str | None]:
        return [event.target for event in self.sink.events]


def test_the_pack_declares_its_metadata_and_blocks() -> None:
    roles = set()
    for found in ecos.pack.declarations.blocks:
        spec = node_spec_of(found)
        assert spec is not None
        roles.add(spec.role)
    assert roles == {
        "ecos.indicator.fetch",
        "ecos.item.fetch",
        "ecos.series.fetch",
        "ecos.table.fetch",
    }


async def test_a_series_is_fetched_with_the_key_in_the_path_only_upstream() -> None:
    setup = Setup(answering(SERIES))

    @setup.app.agent
    async def rate(ctx: Context) -> series.SeriesPage:
        return await ecos.series.fetch(
            ctx, "722Y001", "M", start="202301", end="202302", items=["0101000"], count=10
        )

    page = await setup.app.arun(rate)
    assert [(found.time, found.value) for found in page.observations] == [
        ("202301", Decimal("3.5")),
        ("202302", Decimal("3.5")),
    ]
    sent = setup.sent[0]
    assert sent.method == "GET"
    assert str(sent.url) == (
        f"{ecos.ORIGIN}/api/StatisticSearch/{KEY}/json/kr/1/10/722Y001/M/202301/202302/0101000"
    )
    (described,) = setup.described
    assert described["path"] == "/api/StatisticSearch/json/kr/1/10/722Y001/M/202301/202302/0101000"
    assert KEY not in repr(described)
    assert setup.targets().count("service_call:ecos.http") == 2
    roles = [event.attributes.get("role") for event in setup.sink.events]
    assert roles.count("ecos.series.fetch") == 2
    assert KEY not in setup.audit_text()


@pytest.mark.parametrize(
    ("payload", "call", "path"),
    [
        (INDICATORS, lambda ctx: ecos.indicator.fetch(ctx), "KeyStatisticList/{}/json/kr/1/100"),
        (
            TABLES,
            lambda ctx: ecos.table.fetch(ctx, code="722Y001", language="en"),
            "StatisticTableList/{}/json/en/1/100/722Y001",
        ),
        (
            ITEMS,
            lambda ctx: ecos.item.fetch(ctx, "722Y001", first=101, count=50),
            "StatisticItemList/{}/json/kr/101/150/722Y001",
        ),
    ],
)
async def test_lists_are_fetched_through_the_mediated_provider(
    payload: Any, call: Callable[[Context], Any], path: str
) -> None:
    setup = Setup(answering(payload))

    @setup.app.agent
    async def listing(ctx: Context) -> Any:
        return await call(ctx)

    found = await setup.app.arun(listing)
    assert found
    assert setup.sent[0].url.path == "/api/" + path.format(KEY)
    assert KEY not in setup.audit_text()


async def test_no_data_gives_an_empty_page() -> None:
    setup = Setup(
        answering({"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}})
    )

    @setup.app.agent
    async def rate(ctx: Context) -> series.SeriesPage:
        return await ecos.series.fetch(ctx, "722Y001", "A", start="1990", end="1991")

    page = await setup.app.arun(rate)
    assert (page.observations, page.total_count) == ((), 0)


@pytest.mark.parametrize(
    ("handler", "status"),
    [
        (
            answering({"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}}),
            "INFO-100",
        ),
        (answering({"RESULT": {"CODE": "ERROR-602"}}), "ERROR-602"),
        (answering({}, status=500), "http 500"),
        (lambda request: httpx2.Response(200, content=b"<html>maintenance</html>"), "invalid"),
    ],
)
async def test_refusals_raise_a_response_error_without_the_key(
    handler: Handler, status: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def key_statistics(ctx: Context) -> tuple[indicator.Indicator, ...]:
        return await ecos.indicator.fetch(ctx)

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(key_statistics)
    assert raised.value.status == status
    assert KEY not in str(raised.value)
    assert KEY not in setup.audit_text()


async def test_a_bad_query_is_refused_before_any_request() -> None:
    setup = Setup(answering(SERIES))

    @setup.app.agent
    async def wrong(ctx: Context) -> series.SeriesPage:
        return await ecos.series.fetch(ctx, "722Y001", "M", start="2023", end="202302")

    with pytest.raises(ValueError, match="start"):
        await setup.app.arun(wrong)
    assert setup.sent == []


async def test_without_the_provider_the_fix_is_named() -> None:
    setup = Setup(answering(SERIES), register=False)

    @setup.app.agent
    async def key_statistics(ctx: Context) -> tuple[indicator.Indicator, ...]:
        return await ecos.indicator.fetch(ctx)

    with pytest.raises(SdkError, match="app.provider"):
        await setup.app.arun(key_statistics)


def test_the_key_comes_from_the_argument_or_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(transport.ENVIRONMENT, raising=False)
    with pytest.raises(ValueError, match="ECOS_API_KEY") as raised:
        ecos.KeyTransport()
    assert raised.value.__context__ is None
    for bad in ["  ", "key/with/slash", "a" * 65, 123]:
        with pytest.raises(ValueError, match="letters and digits") as raised:
            ecos.KeyTransport(bad)  # type: ignore[arg-type]
        assert "slash" not in str(raised.value)
    monkeypatch.setenv(transport.ENVIRONMENT, f" {KEY} ")
    keyed = ecos.KeyTransport()
    assert KEY not in repr(keyed)
    assert repr(keyed) == "KeyTransport(key=<hidden>)"


async def test_the_key_from_the_environment_is_put_after_the_service_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[httpx2.Request] = []

    def upstream(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={})

    monkeypatch.setenv(transport.ENVIRONMENT, KEY)
    keyed = ecos.KeyTransport(upstream=httpx2.MockTransport(upstream))
    request = httpx2.Request("GET", f"{ecos.ORIGIN}/api/KeyStatisticList/json/kr/1/10")
    await keyed.handle_async_request(request)
    assert str(sent[0].url) == f"{ecos.ORIGIN}/api/KeyStatisticList/{KEY}/json/kr/1/10"
    assert KEY not in str(request.url)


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
    import tystio.agent.bridge.transport as bridge

    made: list[Upstream] = []

    def environment() -> Upstream:
        made.append(Upstream())
        return made[-1]

    monkeypatch.setattr(bridge, "EnvironmentTransport", environment)
    keyed = ecos.KeyTransport(KEY)
    await keyed.handle_async_request(httpx2.Request("GET", f"{ecos.ORIGIN}/api/A/json"))
    await keyed.handle_async_request(httpx2.Request("GET", f"{ecos.ORIGIN}/api/A/json"))
    assert len(made) == 1
    await keyed.aclose()
    await keyed.aclose()
    assert made[0].closed == 1


async def test_an_injected_upstream_is_borrowed_and_never_closed() -> None:
    upstream = Upstream()
    keyed = ecos.KeyTransport(KEY, upstream=upstream)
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
        (streamed(1024 * 1024, 11), "too large"),
    ],
)
async def test_deep_or_oversized_responses_are_response_errors(
    handler: Handler, status: str
) -> None:
    setup = Setup(handler)

    @setup.app.agent
    async def key_statistics(ctx: Context) -> tuple[indicator.Indicator, ...]:
        return await ecos.indicator.fetch(ctx)

    with pytest.raises(response.ResponseError) as raised:
        await setup.app.arun(key_statistics)
    assert raised.value.status == status


async def test_an_oversized_response_from_another_transport_is_refused() -> None:
    setup = Setup(answering(SERIES), register=False)
    setup.app.provider(
        ecos.PROVIDER,
        origins=[ecos.ORIGIN],
        transport=httpx2.MockTransport(sized(b" " * (transport.MAX_RESPONSE_BYTES + 1))),
        kind="service",
    )

    @setup.app.agent
    async def key_statistics(ctx: Context) -> tuple[indicator.Indicator, ...]:
        return await ecos.indicator.fetch(ctx)

    with pytest.raises(response.ResponseError, match="larger than 10485760 bytes"):
        await setup.app.arun(key_statistics)


def failing(error: Exception) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return httpx2.MockTransport(handler)


@pytest.mark.parametrize(
    ("raised", "kind", "message"),
    [
        (httpx2.ConnectError(f"refused /api/A/{KEY}/json"), httpx2.ConnectError, "A/<hidden>/"),
        (ValueError(f"bad {KEY}"), ValueError, "bad <hidden>"),
        (KeyError(KEY), RuntimeError, "^packs/ecos/transport.py: upstream: KeyError: '<hidden>'"),
    ],
)
async def test_upstream_errors_are_raised_again_without_the_key(
    raised: Exception, kind: type[Exception], message: str
) -> None:
    keyed = ecos.KeyTransport(KEY, upstream=failing(raised))
    request = httpx2.Request("GET", f"{ecos.ORIGIN}/api/A/json")
    with pytest.raises(kind, match=message) as caught:
        await keyed.handle_async_request(request)
    assert KEY not in str(caught.value)
    assert (caught.value.__cause__, caught.value.__context__) == (None, None)
