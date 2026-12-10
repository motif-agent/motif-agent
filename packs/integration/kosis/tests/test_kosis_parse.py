from decimal import Decimal
from typing import Any, cast

import pytest

from motif.agent.core.values import json_value
from motif.packs.kosis import data, response, table

POPULATION = "DT_1B040A3"


def datum_row(**changes: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "ORG_ID": "101",
        "TBL_ID": POPULATION,
        "TBL_NM": "행정구역(시군구)별, 성별 인구수",
        "C1": "11",
        "C1_NM": "서울특별시",
        "C1_OBJ_NM": "행정구역(시군구)별",
        "C2": "1",
        "C2_NM": "남자",
        "C2_OBJ_NM": None,
        "ITM_ID": "T20",
        "ITM_NM": "총인구수",
        "UNIT_NM": "명",
        "PRD_SE": "Y",
        "PRD_DE": "2020",
        "DT": "4714861",
    }
    row.update(changes)
    return row


def test_a_data_query_is_built_and_checked() -> None:
    assert data.encode(
        "101", POPULATION, "M", items=["ALL"], levels=[["ALL"], ["1", "2"]], latest=3
    ) == {
        "method": "getList",
        "format": "json",
        "jsonVD": "Y",
        "orgId": "101",
        "tblId": POPULATION,
        "itmId": "ALL",
        "objL1": "ALL",
        "objL2": "1 2",
        "prdSe": "M",
        "newEstPrdCnt": "3",
    }
    query = data.encode(
        "101",
        POPULATION,
        "Q",
        items=("T1.0", "T-2"),
        levels=[["A"]] * 8,
        start="202001",
        end="202104",
    )
    assert (query["itmId"], query["objL8"], query["startPrdDe"], query["endPrdDe"]) == (
        "T1.0 T-2",
        "A",
        "202001",
        "202104",
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"organization": "A1"}, "organization: 'A1' must be 1 to 10 digits"),
        ({"table": "DT 1"}, "table: 'DT 1'"),
        ({"cycle": "IR"}, "cycle: 'IR'"),
        ({"items": "T20"}, "items: give the codes as a sequence"),
        ({"items": cast(Any, {"T20"})}, "items: give the codes as a sequence"),
        ({"items": []}, "items: give 1 to 100 codes"),
        ({"items": ["T"] * 101}, "items: give 1 to 100 codes"),
        ({"items": ["ALL", "T20"]}, "items: ALL stands alone"),
        ({"items": ["T+20"]}, "items: 'T\\+20'"),
        ({"levels": "ALL"}, "levels: give a sequence"),
        ({"levels": cast(Any, None)}, "levels: give a sequence"),
        ({"levels": [["A"]] * 9}, "levels: give 1 to 8"),
        ({"levels": [["A"], "B"]}, "levels\\[1\\]: give the codes as a sequence"),
        ({"start": "2020", "end": "2021", "latest": 2}, "latest: give either"),
        ({"start": None, "end": None, "latest": 0}, "latest: 0 must be from 1 to 100"),
        ({"start": None, "end": None, "latest": True}, "latest: True"),
        ({"start": None, "end": None, "latest": 101}, "latest: 101"),
        ({"start": None}, "start: None must be YYYY"),
        ({"end": "20201"}, "end: '20201'"),
        ({"end": "2019"}, "start: 2020 does not come before end 2019"),
        ({"end": "202101"}, "start: 2020 does not come before end 202101"),
    ],
)
def test_a_bad_data_query_is_refused(changes: dict[str, Any], message: str) -> None:
    arguments: dict[str, Any] = {
        "organization": "101",
        "table": POPULATION,
        "cycle": "Y",
        "items": ["T20"],
        "levels": [["ALL"]],
        "start": "2020",
        "end": "2020",
    }
    arguments.update(changes)
    positional = (arguments.pop("organization"), arguments.pop("table"), arguments.pop("cycle"))
    with pytest.raises(ValueError, match=message) as raised:
        data.encode(*positional, **arguments)
    assert str(raised.value).startswith("packs/kosis/data.py: ")


def test_rows_are_read_with_classifications_and_decimal_values() -> None:
    rows = data.parse(
        [
            datum_row(),
            datum_row(DT="-1.25", C2=None, C2_NM=None, TBL_NM=" "),
            datum_row(DT="-", UNIT_NM=None),
            datum_row(DT="X"),
            datum_row(DT=None),
        ]
    )
    assert rows[0] == data.Datum(
        organization="101",
        table=POPULATION,
        table_name="행정구역(시군구)별, 성별 인구수",
        item="T20",
        item_name="총인구수",
        classifications=(
            data.Classification("11", "서울특별시", "행정구역(시군구)별"),
            data.Classification("1", "남자", None),
        ),
        unit="명",
        cycle="Y",
        period="2020",
        text="4714861",
        value=Decimal("4714861"),
    )
    assert (rows[1].value, len(rows[1].classifications), rows[1].table_name) == (
        Decimal("-1.25"),
        1,
        None,
    )
    assert [(row.text, row.value) for row in rows[2:]] == [("-", None), ("X", None), (None, None)]
    assert rows[0].item_name == "총인구수"
    assert json_value(rows[0])["value"] == "4714861"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"ORG_ID": None}, "ORG_ID: is missing"),
        ({"ITM_ID": ""}, "ITM_ID: is missing"),
        ({"PRD_DE": 2020}, "PRD_DE: int value is not text"),
        ({"DT": 4714861}, "DT: int value is not text"),
    ],
)
def test_a_malformed_row_is_a_response_error(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(response.ResponseError, match=message):
        data.parse([datum_row(**changes)])


@pytest.mark.parametrize(
    ("payload", "status", "message"),
    [
        ({"err": "20", "errMsg": "필수요청변수값이 누락되었습니다."}, "20", "필수요청변수"),
        ({"err": "40"}, "40", "the call limit is reached"),
        ({"err": 99, "errMsg": ""}, "99", "unknown status"),
        ({"err": ""}, "invalid", "neither rows nor an error"),
        ({"rows": []}, "invalid", "neither rows nor an error"),
        ("rows", "invalid", "not a list of objects"),
        ([1, 2], "invalid", "not a list of objects"),
    ],
)
def test_errors_raise_a_response_error(payload: Any, status: str, message: str) -> None:
    with pytest.raises(response.ResponseError, match=message) as raised:
        data.parse(payload)
    assert raised.value.status == status
    assert str(raised.value).startswith("packs/kosis/response.py: status")


def test_no_data_gives_no_rows() -> None:
    assert data.parse({"err": 30, "errMsg": "데이터가 존재하지 않습니다."}) == ()
    assert data.parse([]) == ()


def test_a_table_search_is_built_checked_and_read() -> None:
    assert table.encode(" 인구 ") == {
        "method": "getList",
        "format": "json",
        "jsonVD": "Y",
        "searchNm": "인구",
        "sort": "RANK",
        "startCount": "1",
        "resultCount": "20",
    }
    query = table.encode("인구", organization="101", order="DATE", first=21, count=100)
    assert (query["orgId"], query["sort"], query["startCount"], query["resultCount"]) == (
        "101",
        "DATE",
        "21",
        "100",
    )
    found = table.parse(
        [
            {
                "ORG_ID": "101",
                "ORG_NM": "통계청",
                "TBL_ID": POPULATION,
                "TBL_NM": "행정구역(시군구)별, 성별 인구수",
                "STAT_NM": "주민등록인구현황",
                "STRT_PRD_DE": "2011",
                "END_PRD_DE": "2020",
            },
            {"ORG_ID": "101", "TBL_ID": "DT_X"},
        ]
    )
    assert found[0] == table.Table(
        "101",
        "통계청",
        POPULATION,
        "행정구역(시군구)별, 성별 인구수",
        "주민등록인구현황",
        "2011",
        "2020",
    )
    assert found[1] == table.Table("101", None, "DT_X", None, None, None, None)
    assert (found[0].organization_name, found[0].start, found[0].end) == ("통계청", "2011", "2020")
    with pytest.raises(response.ResponseError, match="TBL_ID: is missing"):
        table.parse([{"ORG_ID": "101"}])


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: table.encode(""), "text: give 1 to 100"),
        (lambda: table.encode("   "), "text: give 1 to 100"),
        (lambda: table.encode("가" * 101), "text: give 1 to 100"),
        (lambda: table.encode(cast(Any, 3)), "text: give 1 to 100"),
        (lambda: table.encode("인구", order=cast(Any, "NAME")), "order: 'NAME'"),
        (lambda: table.encode("인구", first=0), "first:"),
        (lambda: table.encode("인구", first=cast(Any, "1")), "first:"),
        (lambda: table.encode("인구", count=101), "count: 101"),
        (lambda: table.encode("인구", count=cast(Any, None)), "count: None"),
        (lambda: table.encode("인구", organization="1 0"), "organization: '1 0'"),
    ],
)
def test_a_bad_table_search_is_refused(call: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message) as raised:
        call()
    assert str(raised.value).startswith("packs/kosis/table.py: ")


def test_status_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        response.STATUSES["X"] = "y"  # type: ignore[index]
    assert response.NO_DATA in response.STATUSES
    assert data.CYCLES == frozenset({"Y", "H", "Q", "M", "D"})
