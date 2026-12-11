from datetime import date, datetime
from typing import Any, cast

import pytest

from motif.agent.core.values import json_value
from motif.packs.business import authenticity, number, response, status

ACTIVE = "1234567891"


def status_row(**changes: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "b_no": ACTIVE,
        "b_stt": "폐업자",
        "b_stt_cd": "03",
        "tax_type": "부가가치세 간이과세자",
        "tax_type_cd": "02",
        "end_dt": "20231231",
        "utcc_yn": "N",
        "tax_type_change_dt": "20210701",
        "invoice_apply_dt": "",
    }
    row.update(changes)
    return row


def ok(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"request_cnt": len(rows), "status_code": "OK", "data": list(rows)}


@pytest.mark.parametrize(
    ("value", "expected"),
    [("124-81-00998", "1248100998"), (" 123 45 67891 ", ACTIVE), ("0000000000", "0000000000")],
)
def test_numbers_with_a_matching_check_digit_are_valid(value: str, expected: str) -> None:
    checked = number.validate(value)
    assert (checked.valid, checked.value, checked.reason) == (True, expected, None)
    assert number.normalize(value) == expected


@pytest.mark.parametrize(
    ("value", "shown", "reason"),
    [
        ("123-45-67890", "1234567890", "check digit does not match"),
        ("123-45-6789", "123-45-6789", "10 digits"),
        ("12345678901", "12345678901", "10 digits"),
        ("１２３４５６７８９１", "１２３４５６７８９１", "10 digits"),
        ("123.45.67891", "123.45.67891", "10 digits"),
    ],
)
def test_malformed_numbers_are_invalid(value: str, shown: str, reason: str) -> None:
    checked = number.validate(value)
    assert (checked.valid, checked.value) == (False, shown)
    assert checked.reason is not None and reason in checked.reason
    with pytest.raises(ValueError, match=f"packs/business/number.py: value: .*{reason}"):
        number.normalize(value)


@pytest.mark.parametrize("value", ["", "   ", "1" * 33, 1234567891, None])
def test_a_number_that_is_not_short_text_is_refused(value: Any) -> None:
    with pytest.raises(ValueError, match="give the number as 1 to 32 characters"):
        number.validate(value)


def test_a_status_query_is_built_and_checked() -> None:
    assert status.encode(["123-45-67891", "1010000002"]) == {"b_no": [ACTIVE, "1010000002"]}
    assert len(status.encode([ACTIVE] * 100)["b_no"]) == 100
    for bad, message in [
        (ACTIVE, "as a sequence"),
        (cast(Any, {ACTIVE}), "as a sequence"),
        ([], "1 to 100"),
        ([ACTIVE] * 101, "1 to 100"),
    ]:
        with pytest.raises(ValueError, match=f"packs/business/status.py: numbers: .*{message}"):
            status.encode(bad)


def test_status_rows_are_read_with_dates_and_states() -> None:
    closed, suspended, unknown = status.parse(
        ok(
            status_row(),
            status_row(b_stt="휴업자", b_stt_cd="02", end_dt="", tax_type_change_dt=None),
            status_row(
                b_stt="",
                b_stt_cd="",
                tax_type="국세청에 등록되지 않은 사업자등록번호입니다.",
                tax_type_cd="",
                end_dt="",
                tax_type_change_dt="",
            ),
        )
    )
    assert closed == status.Status(
        number=ACTIVE,
        registered=True,
        state=status.State.CLOSED,
        state_name="폐업자",
        tax_type="02",
        tax_type_name="부가가치세 간이과세자",
        closed=date(2023, 12, 31),
        tax_type_changed=date(2021, 7, 1),
        invoice_applied=None,
    )
    assert (suspended.state, suspended.closed, suspended.tax_type_changed) == (
        status.State.SUSPENDED,
        None,
        None,
    )
    assert (unknown.registered, unknown.state, unknown.tax_type, unknown.state_name) == (
        False,
        None,
        None,
        None,
    )
    assert (closed.invoice_applied, unknown.invoice_applied) == (None, None)
    assert json_value(closed)["state"] == "03"
    assert json_value(closed)["closed"] == "2023-12-31"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"b_no": ""}, "b_no: is missing"),
        ({"b_stt_cd": "04"}, "b_stt_cd: '04' is not 01, 02 or 03"),
        ({"b_stt_cd": 1}, "b_stt_cd: int value is not text"),
        ({"end_dt": "2023-12-31"}, "end_dt: '2023-12-31' is not a YYYYMMDD date"),
        ({"end_dt": "20230231"}, "end_dt: '20230231' is not a calendar date"),
    ],
)
def test_a_malformed_status_row_is_a_response_error(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(response.ResponseError, match=message) as raised:
        status.parse(ok(status_row(**changes)))
    assert raised.value.status == "invalid"


@pytest.mark.parametrize(
    ("payload", "status_code", "message"),
    [
        ({"status_code": "REQUEST_DATA_MALFORMED"}, "REQUEST_DATA_MALFORMED", "refused"),
        ({"status_code": "X" * 50}, "X" * 40, "refused"),
        ({"data": []}, "invalid", "no status_code"),
        ([], "invalid", "no status_code"),
        ({"status_code": "OK"}, "invalid", "not a list of objects"),
        ({"status_code": "OK", "data": ["row"]}, "invalid", "not a list of objects"),
    ],
)
def test_other_answers_raise_a_response_error(payload: Any, status_code: str, message: str) -> None:
    with pytest.raises(response.ResponseError, match=message) as raised:
        status.parse(payload)
    assert raised.value.status == status_code
    assert str(raised.value).startswith("packs/business/response.py: status")


def test_an_authenticity_query_is_built_and_checked() -> None:
    body = authenticity.encode(
        [
            authenticity.Registration("123-45-67891", "20200102", " 홍길동 "),
            authenticity.Registration(
                ACTIVE,
                datetime(2020, 1, 2, 9, 30),
                "홍길동",
                name="길동상회",
                corporate_number="110111-1234567",
            ),
        ]
    )
    assert body["businesses"][0] == {
        "b_no": ACTIVE,
        "start_dt": "20200102",
        "p_nm": "홍길동",
        "p_nm2": "",
        "b_nm": "",
        "corp_no": "",
        "b_sector": "",
        "b_type": "",
        "b_adr": "",
    }
    second = body["businesses"][1]
    assert (second["start_dt"], second["b_nm"], second["corp_no"]) == (
        "20200102",
        "길동상회",
        "1101111234567",
    )


@pytest.mark.parametrize(
    ("registrations", "message"),
    [
        (cast(Any, "registrations"), "registrations: give the registrations as a sequence"),
        ([], "registrations: give 1 to 100"),
        ([authenticity.Registration(ACTIVE, "20200102", "홍길동")] * 101, "give 1 to 100"),
        ([cast(Any, {"b_no": ACTIVE})], "each must be a Registration"),
        ([authenticity.Registration("1234567890", "20200102", "홍길동")], "check digit"),
        ([authenticity.Registration(ACTIVE, "2020-01-02", "홍길동")], "start: '2020-01-02'"),
        ([authenticity.Registration(ACTIVE, "20200230", "홍길동")], "not a calendar date"),
        ([authenticity.Registration(ACTIVE, cast(Any, 20200102), "홍길동")], "start: 20200102"),
        ([authenticity.Registration(ACTIVE, "20200102", " ")], "representative: give 1 to 100"),
        ([authenticity.Registration(ACTIVE, "20200102", "가" * 101)], "representative"),
        ([authenticity.Registration(ACTIVE, "20200102", "홍길동", name="")], "name: give"),
        (
            [authenticity.Registration(ACTIVE, "20200102", "홍길동", corporate_number="123")],
            "corporate_number: must be 13 digits",
        ),
        (
            [
                authenticity.Registration(
                    ACTIVE, "20200102", "홍길동", corporate_number=cast(Any, 1101111234567)
                )
            ],
            "corporate_number",
        ),
    ],
)
def test_a_bad_authenticity_query_is_refused(registrations: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        authenticity.encode(registrations)


def test_authenticity_rows_are_read() -> None:
    matched, unmatched, bare = authenticity.parse(
        ok(
            {"b_no": ACTIVE, "valid": "01", "request_param": {}, "status": status_row()},
            {"b_no": "1010000002", "valid": "02", "valid_msg": "확인할 수 없습니다.", "status": {}},
            {"b_no": ACTIVE, "valid": "01"},
        )
    )
    assert (matched.valid, matched.message) == (True, None)
    assert matched.status is not None and matched.status.state is status.State.CLOSED
    assert (unmatched.number, unmatched.valid, unmatched.message, unmatched.status) == (
        "1010000002",
        False,
        "확인할 수 없습니다.",
        None,
    )
    assert (bare.valid, bare.status) == (True, None)
    assert authenticity.VERDICTS == {"01": True, "02": False}


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"b_no": ACTIVE}, "valid: is missing"),
        ({"b_no": ACTIVE, "valid": "03"}, "valid: '03' is not 01 or 02"),
        ({"valid": "02"}, "b_no: is missing"),
        ({"b_no": ACTIVE, "valid": "01", "status": "01"}, "status: '01' is not an object"),
        ({"b_no": ACTIVE, "valid": "01", "status": {"b_stt_cd": "01"}}, "b_no: is missing"),
    ],
)
def test_a_malformed_authenticity_row_is_a_response_error(
    row: dict[str, Any], message: str
) -> None:
    with pytest.raises(response.ResponseError, match=message):
        authenticity.parse(ok(row))
