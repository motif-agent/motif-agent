import time
from datetime import date
from decimal import Decimal
from types import ModuleType

import pytest

from motif.packs.zh import _tools, number, period, quantity
from motif.packs.zh import date as dates

TODAY = date(2026, 12, 6)
TIME_LIMIT_SECONDS = 10
THIRTY_DIGITS = "1" + "0" * 29
TOO_MANY_DIGITS = "1" * 41


def test_a_thirty_digit_number_is_read_exactly() -> None:
    assert number.parse(THIRTY_DIGITS).value == Decimal(THIRTY_DIGITS)
    assert number.parse(f"{THIRTY_DIGITS}万亿").value == Decimal(f"{THIRTY_DIGITS}000000000000")
    [found] = number.extract(f"欠{THIRTY_DIGITS}元")
    assert found.value == Decimal(THIRTY_DIGITS)


def test_a_number_with_absurdly_many_digits_is_refused() -> None:
    with pytest.raises(ValueError, match=r"^packs/zh/number.py: text: .* has more than 40 digits"):
        number.parse(TOO_MANY_DIGITS)
    with pytest.raises(ValueError, match=r"has more than 40 digits"):
        number.parse("二〇" * 21)
    assert [item.value for item in number.extract(f"欠{TOO_MANY_DIGITS}元和5元")] == [5]


def test_long_numbers_reach_periods_quantities_dates_and_tools_without_a_crash() -> None:
    assert period.parse(f"{THIRTY_DIGITS}天").days == int(THIRTY_DIGITS)
    assert quantity.parse(f"{THIRTY_DIGITS}公斤").value == Decimal(THIRTY_DIGITS)
    with pytest.raises(ValueError, match=r"^packs/zh/period.py: text: .* has no count"):
        period.parse(f"{TOO_MANY_DIGITS}天")
    with pytest.raises(ValueError, match=r"^packs/zh/quantity.py: text: .* has no number"):
        quantity.parse(f"{TOO_MANY_DIGITS}公斤")
    assert dates.resolve(f"{THIRTY_DIGITS}天后", TODAY) is None
    assert dates.resolve(f"{TOO_MANY_DIGITS}天后", TODAY) is None


async def test_the_tools_read_long_numbers() -> None:
    assert (await _tools.parse_number(THIRTY_DIGITS))["value"] == THIRTY_DIGITS
    assert [item["value"] for item in await _tools.extract_numbers(THIRTY_DIGITS)] == [
        THIRTY_DIGITS
    ]


@pytest.mark.parametrize(
    ("expression", "today", "message"),
    [
        (None, TODAY, "expression: must be a string"),
        (b"1", TODAY, "expression: must be a string"),
        ("明天", None, "today: must be a date"),
        ("明天", "2026-12-06", "today: must be a date"),
    ],
)
def test_date_rules_refuse_values_of_the_wrong_type(
    expression: object, today: object, message: str
) -> None:
    with pytest.raises(ValueError, match=rf"^packs/zh/date.py: {message}"):
        dates.resolve(expression, today)  # type: ignore[arg-type]


def test_an_over_long_date_expression_is_left_to_the_model() -> None:
    assert dates.resolve("明天" + "。" * 300, TODAY) is None


@pytest.mark.parametrize("module", [number, period, quantity, dates])
def test_module_constants_are_read_only(module: ModuleType) -> None:
    mutable = [
        name
        for name, value in vars(module).items()
        if name.isupper() and isinstance(value, dict | list | set)
    ]
    assert mutable == []


ADVERSARIAL = 200_000


@pytest.mark.parametrize(
    "text",
    [
        "三" * ADVERSARIAL,
        "三个" * (ADVERSARIAL // 2),
        "一千多万元" * (ADVERSARIAL // 5),
        "约" * ADVERSARIAL + "3个",
        "-" * ADVERSARIAL + "5",
        "1" * ADVERSARIAL,
        "1,2" * (ADVERSARIAL // 3),
        "三点" * (ADVERSARIAL // 2),
        "二〇" * (ADVERSARIAL // 2) + "年",
        "多" * ADVERSARIAL,
    ],
)
def test_extracting_from_adversarial_text_takes_linear_time(text: str) -> None:
    started = time.perf_counter()
    number.extract(text)
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


def refused_quickly(function: object, text: str) -> None:
    started = time.perf_counter()
    with pytest.raises(ValueError):
        function(text)  # type: ignore[operator]
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


def test_parsing_adversarial_text_takes_linear_time() -> None:
    gap = " " * ADVERSARIAL
    refused_quickly(number.parse, "三" * ADVERSARIAL)
    refused_quickly(number.parse, "三点" * (ADVERSARIAL // 2))
    refused_quickly(period.parse, f"一{gap}x")
    refused_quickly(period.parse, "一天" * (ADVERSARIAL // 2))
    refused_quickly(period.parse, "一" * ADVERSARIAL + "天")
    refused_quickly(quantity.parse, f"1{gap}1公斤")
    started = time.perf_counter()
    assert dates.resolve("三" * ADVERSARIAL + "天后", TODAY) is None
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS
