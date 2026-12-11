from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

import pytest

from motif.agent.core.values import json_value
from motif.packs.dart import amount, corporation, filing, response, statement

SAMSUNG = "00126380"

FILINGS: dict[str, Any] = {
    "status": "000",
    "message": "정상",
    "page_no": 1,
    "page_count": 10,
    "total_count": 2,
    "total_page": 1,
    "list": [
        {
            "corp_code": SAMSUNG,
            "corp_name": "삼성전자",
            "stock_code": "005930",
            "corp_cls": "Y",
            "report_nm": "사업보고서 (2023.12)",
            "rcept_no": "20240312000736",
            "flr_nm": "삼성전자",
            "rcept_dt": "20240312",
            "rm": "연",
        },
        {
            "corp_code": SAMSUNG,
            "corp_name": "삼성전자",
            "stock_code": " ",
            "corp_cls": "Y",
            "report_nm": "[기재정정]사업보고서 (2023.12)  ",
            "rcept_no": "20240320000123",
            "flr_nm": "삼성전자",
            "rcept_dt": "20240320",
            "rm": None,
        },
    ],
}


def account_row(**changes: Any) -> dict[str, Any]:
    row = {
        "rcept_no": "20240312000736",
        "bsns_year": "2023",
        "stock_code": "005930",
        "reprt_code": "11011",
        "account_nm": "당기순이익",
        "fs_div": "CFS",
        "fs_nm": "연결재무제표",
        "sj_div": "IS",
        "sj_nm": "손익계산서",
        "thstrm_nm": "제 55 기",
        "thstrm_dt": "2023.01.01 ~ 2023.12.31",
        "thstrm_amount": "15,487,100,000,000",
        "frmtrm_nm": "제 54 기",
        "frmtrm_dt": "2022.01.01 ~ 2022.12.31",
        "frmtrm_amount": "55,654,077,000,000",
        "bfefrmtrm_nm": "제 53 기",
        "bfefrmtrm_dt": "2021.01.01 ~ 2021.12.31",
        "bfefrmtrm_amount": "39,907,450,000,000",
        "ord": "27",
        "currency": "KRW",
    }
    row.update(changes)
    return row


ACCOUNTS: dict[str, Any] = {
    "status": "000",
    "message": "정상",
    "list": [
        account_row(),
        account_row(fs_div="OFS", thstrm_amount="-1,234", frmtrm_amount="-", ord="5"),
        account_row(
            reprt_code="11012",
            thstrm_add_amount="2,000",
            frmtrm_add_amount="",
            bfefrmtrm_amount=None,
            bfefrmtrm_nm=None,
            ord=None,
        ),
    ],
}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,234,567", Decimal("1234567")),
        ("-1,234", Decimal("-1234")),
        ("  42 ", Decimal("42")),
        ("1234567", Decimal("1234567")),
        ("0", Decimal("0")),
        ("12.50", Decimal("12.50")),
        ("-", None),
        ("", None),
        (None, None),
    ],
)
def test_amounts_are_read_as_decimals_or_none(text: str | None, expected: Decimal | None) -> None:
    assert amount.parse(text) == expected


@pytest.mark.parametrize("text", ["1,23", "12a", "--1", "1,234,", "(1,234)", "1.2.3"])
def test_text_that_is_not_an_amount_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="packs/dart/amount.py: amount"):
        amount.parse(text)


def test_an_amount_that_is_not_text_is_refused() -> None:
    with pytest.raises(ValueError, match="is not text"):
        amount.parse(1234)  # type: ignore[arg-type]


def test_corporation_codes_are_eight_digits() -> None:
    assert corporation.validate(SAMSUNG) == SAMSUNG
    for bad in ["005930", "0012638a", "001263800", "", 126380]:
        with pytest.raises(ValueError, match="packs/dart/corporation.py: corp_code"):
            corporation.validate(bad)  # type: ignore[arg-type]


def test_status_000_gives_rows_and_013_gives_none() -> None:
    assert response.extract(FILINGS) == FILINGS["list"]
    assert response.extract({"status": "000", "message": "정상"}) == []
    assert response.extract({"status": "013", "message": "조회된 데이타가 없습니다."}) == []


@pytest.mark.parametrize(
    ("payload", "status", "message"),
    [
        ({"status": "020", "message": "요청 제한을 초과하였습니다."}, "020", "요청 제한"),
        ({"status": "010"}, "010", "unregistered key"),
        ({"status": "999", "message": ""}, "999", "unknown status"),
        ({"message": "no status"}, "invalid", "no status"),
        (["not", "an", "object"], "invalid", "no status"),
        ({"status": 0}, "invalid", "no status"),
        ({"status": "000", "list": "rows"}, "000", "not a list of objects"),
        ({"status": "000", "list": [1]}, "000", "not a list of objects"),
    ],
)
def test_other_statuses_raise_a_response_error(payload: Any, status: str, message: str) -> None:
    with pytest.raises(response.ResponseError, match=message) as raised:
        response.extract(payload)
    assert raised.value.status == status
    assert str(raised.value).startswith("packs/dart/response.py: status")


def test_a_filing_query_is_built_and_checked() -> None:
    assert filing.encode(SAMSUNG, "20240101", "20240331") == {
        "corp_code": SAMSUNG,
        "bgn_de": "20240101",
        "end_de": "20240331",
        "page_no": "1",
        "page_count": "100",
    }
    query = filing.encode(SAMSUNG, date(2024, 1, 1), date(2024, 1, 1), kind="A", page=2, count=10)
    assert query["pblntf_ty"] == "A"
    assert (query["bgn_de"], query["page_no"], query["page_count"]) == ("20240101", "2", "10")


@pytest.mark.parametrize(
    ("arguments", "options", "message"),
    [
        (("0012638", "20240101", "20240131"), {}, "corp_code"),
        ((SAMSUNG, "2024-01-01", "20240131"), {}, "start: '2024-01-01' must be YYYYMMDD"),
        ((SAMSUNG, "20240101", "20240230"), {}, "end: '20240230' is not a calendar date"),
        ((SAMSUNG, 20240101, "20240131"), {}, "start: 20240101 must be YYYYMMDD"),
        ((SAMSUNG, "20240201", "20240131"), {}, "start: 20240201 is after end 20240131"),
        ((SAMSUNG, "20240101", "20240131"), {"kind": "K"}, "kind: 'K' must be one of ABCDEFGHIJ"),
        ((SAMSUNG, "20240101", "20240131"), {"page": 0}, "page"),
        ((SAMSUNG, "20240101", "20240131"), {"page": True}, "page"),
        ((SAMSUNG, "20240101", "20240131"), {"count": 101}, "count"),
        ((SAMSUNG, "20240101", "20240131"), {"count": "10"}, "count"),
        ((SAMSUNG, "20240101", "20240131"), {"page": 10**5000}, "page: must be a whole"),
        ((SAMSUNG, "20240101", "20240131"), {"kind": []}, "kind: \\[\\] must be one of"),
        ((SAMSUNG, "٢٠٢٤٠١٠١", "20240131"), {}, "start: .* must be YYYYMMDD"),
        (("١٢٣٤٥٦٧٨", "20240101", "20240131"), {}, "corp_code"),
    ],
)
def test_a_bad_filing_query_is_refused(
    arguments: tuple[Any, ...], options: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=f"packs/dart/(filing|corporation).py: .*{message}"):
        filing.encode(*arguments, **options)


def test_a_filing_list_is_read_into_records() -> None:
    page = filing.parse(FILINGS)
    assert (page.page, page.total_pages, page.total_count) == (1, 1, 2)
    first, second = page.filings
    assert first == filing.Filing(
        corp_code=SAMSUNG,
        corp_name="삼성전자",
        corp_class="Y",
        stock_code="005930",
        report_name="사업보고서 (2023.12)",
        receipt_number="20240312000736",
        filer="삼성전자",
        receipt_date=date(2024, 3, 12),
        remark="연",
    )
    assert first.url == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240312000736"
    assert (second.stock_code, second.report_name, second.remark) == (
        None,
        "[기재정정]사업보고서 (2023.12)",
        None,
    )
    assert json_value(page)["filings"][0] == {
        "corp_code": SAMSUNG,
        "corp_name": "삼성전자",
        "corp_class": "Y",
        "stock_code": "005930",
        "report_name": "사업보고서 (2023.12)",
        "receipt_number": "20240312000736",
        "filer": "삼성전자",
        "receipt_date": "2024-03-12",
        "remark": "연",
        "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240312000736",
    }
    with pytest.raises(AttributeError):
        first.corp_name = "other"  # type: ignore[misc]


def test_paging_fields_may_be_text_or_missing() -> None:
    payload = {**FILINGS, "page_no": "3", "total_page": "7"}
    del payload["total_count"]
    page = filing.parse(payload)
    assert (page.page, page.total_pages, page.total_count) == (3, 7, 2)


def test_no_filings_give_an_empty_page() -> None:
    empty = filing.parse({"status": "013", "message": "조회된 데이타가 없습니다."})
    assert empty == filing.FilingPage((), 1, 0, 0)
    assert json_value(empty) == {"filings": [], "page": 1, "total_pages": 0, "total_count": 0}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"rcept_dt": "2024031"}, "rcept_dt: '2024031' is not a YYYYMMDD date"),
        ({"rcept_dt": "2" * 100}, "rcept_dt: '22222222222222222222' is not a YYYYMMDD date"),
        ({"rcept_dt": "20240230"}, "rcept_dt: '20240230' is not a YYYYMMDD date"),
        ({"rcept_dt": 20240312}, "rcept_dt: int value is not text"),
        ({"corp_name": 5}, "corp_name: int value is not text"),
        ({"rcept_no": None}, "rcept_no: is missing from a row"),
        ({"rcept_no": "  "}, "rcept_no: is missing from a row"),
        ({"corp_code": None}, "corp_code: is missing from a row"),
        ({"report_nm": ["x" * 100]}, "report_nm: list value is not text"),
    ],
)
def test_a_malformed_filing_row_is_a_response_error(changes: dict[str, Any], message: str) -> None:
    payload = {**FILINGS, "list": [{**FILINGS["list"][0], **changes}]}
    with pytest.raises(response.ResponseError, match=f"status invalid: {message}$") as raised:
        filing.parse(payload)
    assert raised.value.status == "invalid"


def test_a_filing_row_without_optional_fields_reads_them_as_none() -> None:
    row = {"corp_code": SAMSUNG, "rcept_no": "20240312000736", "rm": "", "flr_nm": " "}
    [found] = filing.parse({"status": "000", "list": [row]}).filings
    assert found == filing.Filing(
        corp_code=SAMSUNG,
        corp_name=None,
        corp_class=None,
        stock_code=None,
        report_name=None,
        receipt_number="20240312000736",
        filer=None,
        receipt_date=None,
        remark=None,
    )
    assert json_value(found)["receipt_date"] is None
    assert found.url == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240312000736"


@pytest.mark.parametrize("value", ["x", True, 1.5])
def test_malformed_paging_is_refused(value: Any) -> None:
    with pytest.raises(response.ResponseError, match="total_page"):
        filing.parse({**FILINGS, "total_page": value})


def test_a_statement_query_is_built_and_checked() -> None:
    assert statement.encode(SAMSUNG, 2023, "11011") == {
        "corp_code": SAMSUNG,
        "bsns_year": "2023",
        "reprt_code": "11011",
    }
    assert statement.encode(SAMSUNG, "2015", "11014")["bsns_year"] == "2015"
    for year in ["2014", "23", "20x3", True, 2014.0]:
        with pytest.raises(ValueError, match="year"):
            statement.encode(SAMSUNG, year, "11011")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="report: '11015'"):
        statement.encode(SAMSUNG, 2023, "11015")
    with pytest.raises(ValueError, match="corp_code"):
        statement.encode("1234", 2023, "11011")


def test_accounts_are_read_with_decimal_amounts() -> None:
    consolidated, separate, half = statement.parse(ACCOUNTS)
    assert consolidated.current == Decimal("15487100000000")
    assert consolidated.previous == Decimal("55654077000000")
    assert consolidated.earlier == Decimal("39907450000000")
    assert consolidated.current_cumulative is None
    assert (consolidated.name, consolidated.statement, consolidated.division) == (
        "당기순이익",
        "IS",
        "CFS",
    )
    assert (consolidated.order, consolidated.currency, consolidated.current_term) == (
        27,
        "KRW",
        "제 55 기",
    )
    assert (separate.current, separate.previous, separate.order) == (Decimal("-1234"), None, 5)
    assert (half.report, half.current_cumulative, half.previous_cumulative) == (
        "11012",
        Decimal("2000"),
        None,
    )
    assert (half.earlier, half.earlier_term, half.order) == (None, None, None)
    assert json_value(separate) == {
        "receipt_number": "20240312000736",
        "year": "2023",
        "report": "11011",
        "division": "OFS",
        "statement": "IS",
        "name": "당기순이익",
        "order": 5,
        "currency": "KRW",
        "current_term": "제 55 기",
        "current": "-1234",
        "current_cumulative": None,
        "previous_term": "제 54 기",
        "previous": None,
        "previous_cumulative": None,
        "earlier_term": "제 53 기",
        "earlier": "39907450000000",
    }


def test_accounts_are_kept_for_one_division_when_asked() -> None:
    assert [found.division for found in statement.parse(ACCOUNTS, division="OFS")] == ["OFS"]
    assert len(statement.parse(ACCOUNTS, division="CFS")) == 2
    assert statement.parse({"status": "013", "message": "조회된 데이타가 없습니다."}) == ()
    with pytest.raises(ValueError, match="division: 'XFS' must be CFS or OFS"):
        statement.parse(ACCOUNTS, division=cast(Any, "XFS"))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"ord": "2a"}, "ord: '2a' is not a whole number of 1 to 9 digits"),
        ({"thstrm_amount": "1,2"}, "thstrm_amount: '1,2' is not an amount"),
        ({"frmtrm_add_amount": 5}, "frmtrm_add_amount: int value is not text"),
        ({"account_nm": 7}, "account_nm: int value is not text"),
        ({"rcept_no": None}, "rcept_no: is missing from a row"),
    ],
)
def test_a_malformed_account_row_is_a_response_error(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(response.ResponseError, match=f"status invalid: {message}$"):
        statement.parse({"status": "000", "list": [account_row(**changes)]})


def test_an_account_row_without_optional_fields_reads_them_as_none() -> None:
    [found] = statement.parse({"status": "000", "list": [{"rcept_no": "20240312000736"}]})
    assert found == statement.Account(
        receipt_number="20240312000736",
        year=None,
        report=None,
        division=None,
        statement=None,
        name=None,
        order=None,
        currency=None,
        current_term=None,
        current=None,
        current_cumulative=None,
        previous_term=None,
        previous=None,
        previous_cumulative=None,
        earlier_term=None,
        earlier=None,
    )


def test_a_datetime_is_taken_as_its_date() -> None:
    query = filing.encode(SAMSUNG, datetime(2024, 1, 1, 9), date(2024, 2, 1))
    assert (query["bgn_de"], query["end_de"]) == ("20240101", "20240201")


@pytest.mark.parametrize("text", ["١٢٣", "１２３", "1" * 65, "-" + "9" * 5000])
def test_amounts_are_ascii_and_bounded(text: str) -> None:
    with pytest.raises(ValueError, match="^packs/dart/amount.py: amount"):
        amount.parse(text)


def test_an_empty_page_keeps_its_paging_fields() -> None:
    payload = {"status": "000", "page_no": 3, "total_count": 25, "total_page": 3, "list": []}
    assert filing.parse(payload) == filing.FilingPage((), 3, 3, 25)
    assert filing.parse({"status": "000", "list": []}) == filing.FilingPage((), 1, 0, 0)


@pytest.mark.parametrize(
    "value", ["²", "٣", "9" * 5000, 10**9, -1, pytest.param(10**5000, id="huge")]
)
def test_paging_fields_are_bounded_ascii_whole_numbers(value: Any) -> None:
    with pytest.raises(
        response.ResponseError,
        match="^packs/dart/response.py: status invalid: total_page: .* is not a whole number below",
    ):
        filing.parse({**FILINGS, "total_page": value})


@pytest.mark.parametrize("order", ["²", "٣", "9" * 5000, "1234567890"])
def test_an_account_order_is_a_bounded_ascii_whole_number(order: str) -> None:
    payload = {"status": "000", "list": [account_row(ord=order)]}
    with pytest.raises(
        response.ResponseError,
        match="^packs/dart/response.py: status invalid: ord: .* 1 to 9 digits",
    ):
        statement.parse(payload)


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: statement.encode(SAMSUNG, "٢٠٢٤", "11011"), "year: '٢٠٢٤' must be a year"),
        (lambda: statement.encode(SAMSUNG, 2023, []), r"report: \[\] must be one of"),  # type: ignore[arg-type]
        (lambda: statement.parse({"status": "013"}, division=[]), r"division: \[\] must be CFS"),  # type: ignore[arg-type]
    ],
)
def test_bad_statement_arguments_are_value_errors(call: Any, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/dart/statement.py: {message}"):
        call()


def test_status_and_report_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        response.STATUSES["999"] = "x"  # type: ignore[index]
    with pytest.raises(TypeError):
        statement.REPORTS["11015"] = "x"  # type: ignore[index]
