from decimal import Decimal
from typing import Any, cast

import pytest

from motif.agent.core.values import json_value
from motif.packs.ecos import indicator, item, response, series, table


def observation_row(**changes: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "STAT_CODE": "200Y101",
        "STAT_NAME": "2.1.1.1. 주요지표(연간지표)",
        "ITEM_CODE1": "10101",
        "ITEM_NAME1": "국내총생산(GDP)(명목, 원화표시)",
        "ITEM_CODE2": None,
        "ITEM_NAME2": None,
        "ITEM_CODE3": None,
        "ITEM_NAME3": None,
        "ITEM_CODE4": None,
        "ITEM_NAME4": None,
        "UNIT_NAME": "십억원 ",
        "WGT": None,
        "TIME": "2021",
        "DATA_VALUE": "2071658.0",
    }
    row.update(changes)
    return row


def series_of(*rows: dict[str, Any], total: Any = None) -> dict[str, Any]:
    count = len(rows) if total is None else total
    return {"StatisticSearch": {"list_total_count": count, "row": list(rows)}}


def test_a_series_path_is_built_and_checked() -> None:
    assert series.encode("200Y101", "A", start="2015", end="2021") == (
        "/api/StatisticSearch/json/kr/1/100/200Y101/A/2015/2021"
    )
    assert series.encode(
        "901Y009",
        "Q",
        start="2020Q1",
        end="2020Q4",
        items=("0", "*AA", "A_1", "B-2"),
        language="en",
        first=11,
        count=1000,
    ) == ("/api/StatisticSearch/json/en/11/1010/901Y009/Q/2020Q1/2020Q4/0/*AA/A_1/B-2")


@pytest.mark.parametrize(
    ("cycle", "start", "end"),
    [
        ("S", "2020S1", "2020S2"),
        ("M", "202001", "202012"),
        ("SM", "202001S1", "202001S2"),
        ("D", "20200229", "20200301"),
    ],
)
def test_each_cycle_takes_its_own_period_format(cycle: Any, start: str, end: str) -> None:
    assert series.encode("X", cycle, start=start, end=end).endswith(f"/X/{cycle}/{start}/{end}")


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: series.encode("X", cast(Any, "W"), start="2020", end="2020"), "cycle: 'W'"),
        (lambda: series.encode("X", "A", start="20", end="2020"), "start: '20' must be YYYY"),
        (lambda: series.encode("X", "M", start="202013", end="202001"), "start: '202013'"),
        (lambda: series.encode("X", "Q", start="2020Q1", end="2020Q5"), "end: '2020Q5'"),
        (lambda: series.encode("X", "D", start="20210229", end="20210301"), "calendar date"),
        (lambda: series.encode("X", "A", start="2021", end="2020"), "2021 is after end 2020"),
        (lambda: series.encode("X", "A", start=cast(Any, 2020), end="2020"), "start: 2020"),
        (lambda: series.encode("a/b", "A", start="2020", end="2020"), "code: 'a/b'"),
        (lambda: series.encode("..", "A", start="2020", end="2020"), "code: '..'"),
        (lambda: series.encode("", "A", start="2020", end="2020"), "code: ''"),
        (lambda: series.encode("X", "A", start="2020", end="2020", items="10101"), "items:"),
        (
            lambda: series.encode("X", "A", start="2020", end="2020", items=cast(Any, {"a"})),
            "items:",
        ),
        (
            lambda: series.encode("X", "A", start="2020", end="2020", items=["1"] * 5),
            "at most 4",
        ),
        (lambda: series.encode("X", "A", start="2020", end="2020", items=["?"]), "items: '?'"),
        (
            lambda: series.encode("X", "A", start="2020", end="2020", language=cast(Any, "ko")),
            "language: 'ko'",
        ),
        (lambda: series.encode("X", "A", start="2020", end="2020", first=0), "first:"),
        (lambda: series.encode("X", "A", start="2020", end="2020", first=True), "first:"),
        (lambda: series.encode("X", "A", start="2020", end="2020", first=10**9), "first:"),
        (lambda: series.encode("X", "A", start="2020", end="2020", count=0), "count: 0"),
        (lambda: series.encode("X", "A", start="2020", end="2020", count=1001), "count: 1001"),
        (lambda: series.encode("X", "A", start="2020", end="2020", count=cast(Any, "9")), "count"),
    ],
)
def test_a_bad_series_query_is_refused(call: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message) as raised:
        call()
    assert str(raised.value).startswith("packs/ecos/series.py: ")


def test_a_series_is_read_with_decimal_values_and_labels() -> None:
    page = series.parse(
        series_of(
            observation_row(),
            observation_row(
                ITEM_CODE2="A",
                ITEM_NAME2=None,
                TIME="2022",
                DATA_VALUE="-0.25",
                WGT="12.5",
            ),
            observation_row(TIME="2023", DATA_VALUE=" ", UNIT_NAME=None, STAT_NAME=""),
            total="3",
        )
    )
    first, second, third = page.observations
    assert page.total_count == 3
    assert first == series.Observation(
        code="200Y101",
        name="2.1.1.1. 주요지표(연간지표)",
        items=(series.Label("10101", "국내총생산(GDP)(명목, 원화표시)"),),
        unit="십억원",
        weight=None,
        time="2021",
        value=Decimal("2071658.0"),
    )
    assert second.items[1] == series.Label("A", None)
    assert (second.value, second.weight) == (Decimal("-0.25"), Decimal("12.5"))
    assert (third.value, third.unit, third.name) == (None, None, None)
    assert json_value(first)["value"] == "2071658.0"


def test_no_data_gives_an_empty_page_and_other_results_raise() -> None:
    empty = series.parse({"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}})
    assert (empty.observations, empty.total_count) == ((), 0)


@pytest.mark.parametrize(
    ("payload", "status", "message"),
    [
        (
            {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}},
            "INFO-100",
            "인증키",
        ),
        ({"RESULT": {"CODE": "ERROR-101", "MESSAGE": ""}}, "ERROR-101", "does not match the cycle"),
        ({"RESULT": {"CODE": "ERROR-999"}}, "ERROR-999", "unknown status"),
        ({"RESULT": {"MESSAGE": "no code"}}, "invalid", "RESULT has no CODE"),
        ({"RESULT": "INFO-200"}, "invalid", "RESULT has no CODE"),
        (["not", "an", "object"], "invalid", "not an object"),
        ({"KeyStatisticList": {}}, "invalid", "no StatisticSearch object"),
        ({"StatisticSearch": {"row": "rows"}}, "invalid", "not a list of objects"),
        ({"StatisticSearch": {"row": [1]}}, "invalid", "not a list of objects"),
        ({"StatisticSearch": {"row": []}}, "invalid", "list_total_count: NoneType value"),
        (series_of(total="1e3"), "invalid", "list_total_count: '1e3'"),
        (series_of(total=-1), "invalid", "list_total_count"),
        (series_of(total=True), "invalid", "list_total_count: bool value"),
        (series_of(total=10**9), "invalid", "list_total_count"),
    ],
)
def test_other_results_raise_a_response_error(payload: Any, status: str, message: str) -> None:
    with pytest.raises(response.ResponseError, match=message) as raised:
        series.parse(payload)
    assert raised.value.status == status
    assert str(raised.value).startswith("packs/ecos/response.py: status")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"STAT_CODE": None}, "STAT_CODE: is missing"),
        ({"TIME": "  "}, "TIME: is missing"),
        ({"TIME": 2021}, "TIME: int value is not text"),
        ({"DATA_VALUE": 3.5}, "DATA_VALUE: float value is not text"),
        ({"DATA_VALUE": "1,234"}, "DATA_VALUE: '1,234' is not a plain decimal"),
        ({"DATA_VALUE": "1e5"}, "DATA_VALUE: '1e5'"),
        ({"DATA_VALUE": "-"}, "DATA_VALUE: '-'"),
        ({"DATA_VALUE": "1" * 40}, "DATA_VALUE: '11111111111111111111' is"),
        ({"WGT": "NaN"}, "WGT: 'NaN'"),
    ],
)
def test_a_malformed_observation_is_a_response_error(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(response.ResponseError, match=message):
        series.parse(series_of(observation_row(**changes)))


def test_key_statistics_are_read() -> None:
    assert indicator.encode() == "/api/KeyStatisticList/json/kr/1/100"
    payload = {
        "KeyStatisticList": {
            "list_total_count": 2,
            "row": [
                {
                    "CLASS_NAME": "시장금리",
                    "KEYSTAT_NAME": "한국은행 기준금리",
                    "DATA_VALUE": "3.5",
                    "CYCLE": "20230301",
                    "UNIT_NAME": "%",
                },
                {"KEYSTAT_NAME": "원/달러 환율(종가)", "DATA_VALUE": ""},
            ],
        }
    }
    assert indicator.parse(payload) == (
        indicator.Indicator("시장금리", "한국은행 기준금리", Decimal("3.5"), "20230301", "%"),
        indicator.Indicator(None, "원/달러 환율(종가)", None, None, None),
    )
    with pytest.raises(response.ResponseError, match="KEYSTAT_NAME: is missing"):
        indicator.parse({"KeyStatisticList": {"list_total_count": 1, "row": [{}]}})
    with pytest.raises(ValueError, match="packs/ecos/indicator.py: count"):
        indicator.encode(count=2000)


def test_tables_are_read_with_their_search_flag() -> None:
    assert table.encode() == "/api/StatisticTableList/json/kr/1/100"
    assert table.encode(code="0000000001", count=5) == (
        "/api/StatisticTableList/json/kr/1/5/0000000001"
    )
    rows = [
        {
            "P_STAT_CODE": "0000000001",
            "STAT_CODE": "722Y001",
            "STAT_NAME": "1.3.1. 한국은행 기준금리 및 여수신금리",
            "CYCLE": "M",
            "SRCH_YN": "Y",
            "ORG_NAME": "한국은행",
        },
        {"STAT_CODE": "0000000001", "STAT_NAME": "1. 통화/금융", "SRCH_YN": "N"},
        {"STAT_CODE": "0000000002"},
    ]
    page = table.parse({"StatisticTableList": {"list_total_count": 9, "row": rows}})
    assert page.total_count == 9
    assert page.tables[0] == table.Table(
        "722Y001", "1.3.1. 한국은행 기준금리 및 여수신금리", "0000000001", "M", True, "한국은행"
    )
    assert [found.searchable for found in page.tables] == [True, False, None]
    assert [found.organization for found in page.tables] == ["한국은행", None, None]
    with pytest.raises(response.ResponseError, match="SRCH_YN: 'y' is not Y or N"):
        table.parse(
            {"StatisticTableList": {"list_total_count": 1, "row": [{**rows[0], "SRCH_YN": "y"}]}}
        )
    with pytest.raises(ValueError, match="packs/ecos/table.py: code"):
        table.encode(code="a b")


def test_items_of_a_table_are_read() -> None:
    assert item.encode("722Y001", first=3, count=2) == "/api/StatisticItemList/json/kr/3/4/722Y001"
    row = {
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
    page = item.parse({"StatisticItemList": {"list_total_count": 1, "row": [row]}})
    assert page.items == (
        item.Item(
            table="722Y001",
            code="0101000",
            name="한국은행 기준금리",
            group="Group1",
            group_name="계정항목",
            parent=None,
            cycle="M",
            start="199905",
            end="202302",
            unit="연%",
        ),
    )
    assert page.items[0].group_name == "계정항목"
    with pytest.raises(response.ResponseError, match="ITEM_CODE: is missing"):
        item.parse({"StatisticItemList": {"list_total_count": 1, "row": [{"STAT_CODE": "X"}]}})
    with pytest.raises(ValueError, match="packs/ecos/item.py: code"):
        item.encode("")


def test_status_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        response.STATUSES["X"] = "y"  # type: ignore[index]
    with pytest.raises(TypeError):
        series.PERIODS["W"] = series.PERIODS["A"]  # type: ignore[index]
    assert response.NO_DATA in response.STATUSES
