from collections.abc import Callable
from datetime import date
from decimal import Decimal
from types import ModuleType

import pytest

from tystio.agent.sdk.testing import LINEAR_LIMIT, text_growth
from tystio.packs.ja import _tools, number, period, quantity, text
from tystio.packs.ja import date as dates

TODAY = date(2026, 12, 6)
THIRTY_DIGITS = "1" + "0" * 29
TOO_MANY_DIGITS = "1" * 41


def test_a_thirty_digit_number_is_read_exactly() -> None:
    assert number.parse(THIRTY_DIGITS).value == Decimal(THIRTY_DIGITS)
    [found] = number.extract(f"借金{THIRTY_DIGITS}円")
    assert found.value == Decimal(THIRTY_DIGITS)


def test_a_number_with_absurdly_many_digits_is_refused() -> None:
    with pytest.raises(ValueError, match=r"^packs/ja/number.py: text: .* has more than 40 digits"):
        number.parse(TOO_MANY_DIGITS)
    assert [item.value for item in number.extract(f"借金{TOO_MANY_DIGITS}円と5円")] == [5]


def test_long_numbers_reach_periods_quantities_dates_and_tools_without_a_crash() -> None:
    assert period.parse(f"{THIRTY_DIGITS}日").days == int(THIRTY_DIGITS)
    assert quantity.parse(f"{THIRTY_DIGITS}キログラム").value == Decimal(THIRTY_DIGITS)
    with pytest.raises(ValueError, match=r"^packs/ja/period.py: text: .* has no count"):
        period.parse(f"{TOO_MANY_DIGITS}日")
    with pytest.raises(ValueError, match=r"^packs/ja/quantity.py: text: .* has no number"):
        quantity.parse(f"{TOO_MANY_DIGITS}キログラム")
    assert dates.resolve(f"{THIRTY_DIGITS}日後", TODAY) is None
    assert dates.resolve(f"{TOO_MANY_DIGITS}日後", TODAY) is None


async def test_the_tools_read_long_numbers() -> None:
    assert (await _tools.parse_number(THIRTY_DIGITS))["value"] == THIRTY_DIGITS


@pytest.mark.parametrize(
    ("expression", "today", "message"),
    [
        (None, TODAY, "expression: must be a string"),
        (b"1", TODAY, "expression: must be a string"),
        ("明日", None, "today: must be a date"),
        ("明日", "2026-12-06", "today: must be a date"),
    ],
)
def test_date_rules_refuse_values_of_the_wrong_type(
    expression: object, today: object, message: str
) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ja/date.py: {message}"):
        dates.resolve(expression, today)  # type: ignore[arg-type]


def test_an_over_long_date_expression_is_left_to_the_model() -> None:
    assert dates.resolve("明日" + "。" * 300, TODAY) is None


def test_an_over_long_value_is_refused() -> None:
    with pytest.raises(ValueError, match=r"^packs/ja/number.py: text: longer than 256"):
        number.parse("1" * 257)


@pytest.mark.parametrize("module", [number, period, quantity, dates, text])
def test_module_constants_are_read_only(module: ModuleType) -> None:
    mutable = [
        name
        for name, value in vars(module).items()
        if name.isupper() and isinstance(value, dict | list | set)
    ]
    assert mutable == []


@pytest.mark.parametrize(
    ("piece", "suffix"),
    [
        ("三", ""),
        ("三人", ""),
        ("一千余万円", ""),
        ("約", "3人"),
        ("-", "5"),
        ("1", ""),
        ("1,2", ""),
        ("余", ""),
        ("万", ""),
        ("1万", ""),
        ("数百", ""),
        ("数", "百人"),
        ("1強", ""),
    ],
)
def test_extracting_from_adversarial_text_takes_linear_time(piece: str, suffix: str) -> None:
    assert text_growth(number.extract, piece, suffix=suffix) < LINEAR_LIMIT


def refusing(read: Callable[[str], object]) -> Callable[[str], None]:
    def refused(value: str) -> None:
        with pytest.raises(ValueError):
            read(value)

    return refused


def left_to_the_model(expression: str) -> None:
    assert dates.resolve(expression, TODAY) is None


@pytest.mark.parametrize(
    ("read", "piece", "prefix", "suffix"),
    [
        (refusing(number.parse), "三", "", ""),
        (refusing(period.parse), " ", "一", "x"),
        (refusing(period.parse), "一日", "", ""),
        (refusing(period.parse), "一", "", "日"),
        (refusing(quantity.parse), " ", "1", "1キロ"),
        (left_to_the_model, "三", "", "日後"),
    ],
)
def test_parsing_adversarial_text_takes_linear_time(
    read: Callable[[str], object], piece: str, prefix: str, suffix: str
) -> None:
    assert text_growth(read, piece, prefix=prefix, suffix=suffix) < LINEAR_LIMIT


@pytest.mark.parametrize("piece", ["ウ゛", "゛", "ｶﾞ", "a "])
def test_normalizing_adversarial_text_takes_linear_time(piece: str) -> None:
    assert text_growth(text.normalize, piece) < LINEAR_LIMIT
