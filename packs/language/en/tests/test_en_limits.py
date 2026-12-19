from collections.abc import Callable
from datetime import date
from decimal import Decimal
from types import ModuleType

import pytest

from tystio.agent.sdk.testing import LINEAR_LIMIT, text_growth
from tystio.packs.en import _tools, number, period, quantity
from tystio.packs.en import date as dates

TODAY = date(2026, 12, 6)
THIRTY_DIGITS = "1" + "0" * 29
TOO_MANY_DIGITS = "1" * 41


def test_a_thirty_digit_number_is_read_exactly() -> None:
    assert number.parse(THIRTY_DIGITS).value == Decimal(THIRTY_DIGITS)
    assert number.parse(f"{THIRTY_DIGITS}.5 million").value == Decimal(f"{THIRTY_DIGITS}500000")
    [found] = number.extract(f"owed {THIRTY_DIGITS} dollars")
    assert found.value == Decimal(THIRTY_DIGITS)


def test_a_number_with_absurdly_many_digits_is_refused() -> None:
    with pytest.raises(ValueError, match=r"^packs/en/number.py: text: .* has more than 40 digits"):
        number.parse(TOO_MANY_DIGITS)
    assert number.extract(f"owed {TOO_MANY_DIGITS} dollars and 5 cents")[0].value == 5


def test_long_numbers_reach_periods_quantities_dates_and_tools_without_a_crash() -> None:
    assert period.parse(f"{THIRTY_DIGITS} days").days == int(THIRTY_DIGITS)
    assert quantity.parse(f"{THIRTY_DIGITS} kg").value == Decimal(THIRTY_DIGITS)
    with pytest.raises(ValueError, match=r"^packs/en/period.py: text: .* has no count"):
        period.parse(f"{TOO_MANY_DIGITS} days")
    with pytest.raises(ValueError, match=r"^packs/en/quantity.py: text: .* has no number"):
        quantity.parse(f"{TOO_MANY_DIGITS} kg")
    assert dates.resolve(f"{THIRTY_DIGITS} days from now", TODAY) is None
    assert dates.resolve(f"in {TOO_MANY_DIGITS} days", TODAY) is None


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
        ("tomorrow", None, "today: must be a date"),
        ("tomorrow", "2026-12-06", "today: must be a date"),
    ],
)
def test_date_rules_refuse_values_of_the_wrong_type(
    expression: object, today: object, message: str
) -> None:
    with pytest.raises(ValueError, match=rf"^packs/en/date.py: {message}"):
        dates.resolve(expression, today)  # type: ignore[arg-type]


def test_an_over_long_date_expression_is_left_to_the_model() -> None:
    assert dates.resolve("tomorrow " + " " * 300 + "x", TODAY) is None


@pytest.mark.parametrize("module", [number, period, quantity, dates])
def test_module_constants_are_read_only(module: ModuleType) -> None:
    mutable = [
        name
        for name, value in vars(module).items()
        if name.isupper() and isinstance(value, dict | list | set)
    ]
    assert mutable == []


@pytest.mark.parametrize(
    ("piece", "prefix", "suffix"),
    [
        ("one ", "", ""),
        ("a hundred and ", "", ""),
        ("the one ", "", ""),
        (" ", "about ", "5"),
        ("nine hundred ninety-nine trillion ", "", ""),
        ("1 million ", "", ""),
        ("-", "", "5"),
        (" ", "5", "or so"),
        ("1,2", "", ""),
        ("1", "", ""),
        ("1.", "", ""),
        ("several hundred ", "", ""),
        ("a couple of ", "", "hundred"),
    ],
)
def test_extracting_from_adversarial_text_takes_linear_time(
    piece: str, prefix: str, suffix: str
) -> None:
    assert text_growth(number.extract, piece, prefix=prefix, suffix=suffix) < LINEAR_LIMIT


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
        (refusing(number.parse), " ", "1", "1"),
        (refusing(number.parse), " ", "1", "x or so"),
        (refusing(number.parse), "one ", "", ""),
        (refusing(period.parse), " ", "1", "x"),
        (refusing(period.parse), "1 day ", "", ""),
        (refusing(quantity.parse), " ", "1", "1 kg"),
        (refusing(lambda gap: quantity.parse(f"1{gap}sq{gap}ft")), " ", "", ""),
        (left_to_the_model, " ", "in ", " days"),
    ],
)
def test_parsing_adversarial_text_takes_linear_time(
    read: Callable[[str], object], piece: str, prefix: str, suffix: str
) -> None:
    assert text_growth(read, piece, prefix=prefix, suffix=suffix) < LINEAR_LIMIT
