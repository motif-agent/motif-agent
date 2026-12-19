from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from tystio.agent.contracts import Money, ParsedDate, ParsedNumber, ParsedPeriod, ParsedQuantity
from tystio.agent.kernel.values import json_value


def unchecked(value: object) -> Any:
    return value


def test_one_number_contract_serves_every_language() -> None:
    readings = [
        ParsedNumber(Decimal("350000000"), True, "삼억 오천만", 0, 6),
        ParsedNumber(Decimal("350000000"), True, "叁亿伍仟万", 0, 5),
        ParsedNumber(Decimal("350000000"), True, "Three hundred fifty million", 0, 27),
    ]
    assert {json_value(reading)["value"] for reading in readings} == {"350000000"}
    assert json_value(readings[0]) == {
        "value": "350000000",
        "exact": True,
        "text": "삼억 오천만",
        "start": 0,
        "end": 6,
    }


def test_dates_periods_quantities_and_money_serialize_as_text() -> None:
    assert json_value(ParsedDate(date(2026, 12, 1), "month", "2026년 12월", 3, 12))["value"] == (
        "2026-12-01"
    )
    assert ParsedPeriod(1, 2, 0, "1년 2개월", 0, 6).iso == "P1Y2M"
    assert json_value(ParsedPeriod(0, 0, 10, "ten days", 0, 8))["value"] == "P10D"
    weight = ParsedQuantity(Decimal("2.5"), "kg", True, "2.5킬로", 0, 5)
    assert json_value(weight)["value"] == "2.5"
    assert json_value(Money(Decimal("12345678901234567.89"), "KRW")) == {
        "amount": "12345678901234567.89",
        "currency": "KRW",
    }


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (
            lambda: ParsedNumber(unchecked(1.5), True, "1.5", 0, 3),
            r"number.py: value: must be a finite",
        ),
        (lambda: ParsedNumber(Decimal("NaN"), True, "x", 0, 1), r"value: must be a finite"),
        (
            lambda: ParsedNumber(Decimal(1), unchecked(1), "1", 0, 1),
            r"exact: must be True or False",
        ),
        (lambda: ParsedNumber(Decimal(1), True, "", 0, 0), r"text: must be a non-empty string"),
        (lambda: ParsedNumber(Decimal(1), True, "1", 2, 1), r"span: start 2 is after end 1"),
        (lambda: ParsedNumber(Decimal(1), True, "1", True, 1), r"start: must be at least 0"),
        (
            lambda: ParsedDate(date(2026, 1, 1), unchecked("week"), "x", 0, 1),
            r"precision: must be one of",
        ),
        (
            lambda: ParsedDate(unchecked("2026-01-01"), "day", "x", 0, 1),
            r"date.py: value: must be a date",
        ),
        (
            lambda: ParsedDate(datetime(2026, 1, 1, 9, 30), "day", "x", 0, 1),
            r"date.py: value: must be a date",
        ),
        (lambda: ParsedPeriod(0, 0, 0, "x", 0, 1), r"period: must not be empty"),
        (lambda: ParsedPeriod(-1, 0, 0, "x", 0, 1), r"years: must be at least 0"),
        (lambda: ParsedQuantity(Decimal(1), "k g", True, "x", 0, 1), r"unit: must be a unit"),
        (lambda: Money(Decimal(1), "krw"), r"currency: must be a three-letter ISO 4217"),
    ],
)
def test_values_outside_the_contract_are_refused(build: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        build()


def test_a_validation_carries_a_reason_only_when_invalid() -> None:
    from tystio.agent.contracts import Validation

    assert json_value(Validation(True, "124-81-00998")) == {
        "valid": True,
        "value": "124-81-00998",
        "reason": None,
    }
    assert Validation(False, "x", "too short").reason == "too short"
    cases: list[tuple[Callable[[], object], str]] = [
        (lambda: Validation(True, "x", "why"), r"a valid value has no reason"),
        (lambda: Validation(False, "x"), r"an invalid value needs a reason"),
        (lambda: Validation(unchecked(1), "x"), r"valid: must be True or False"),
        (lambda: Validation(True, unchecked(1)), r"value: must be a string"),
    ]
    for build, message in cases:
        with pytest.raises(ValueError, match=message):
            build()
