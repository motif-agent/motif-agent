import re
from decimal import Decimal, localcontext

import pytest

from motif.agent.contracts.number import (
    MAX_DIGITS,
    PRECISION,
    WINDOW,
    convert,
    normalize,
    search,
)


@pytest.mark.parametrize(
    ("numeral", "value"),
    [
        ("0", Decimal("0")),
        ("1,234", Decimal("1234")),
        ("1,234.50", Decimal("1234.50")),
        ("007", Decimal("7")),
        ("１２", Decimal("12")),
        ("9" * MAX_DIGITS, Decimal("9" * MAX_DIGITS)),
        ("10," + "000," * 11 + "000.5", Decimal("1" + "0" * 37 + ".5")),
    ],
)
def test_a_numeral_is_read_exactly_without_its_commas(numeral: str, value: Decimal) -> None:
    converted = convert(numeral)
    assert converted == value
    assert str(converted) == str(value)


@pytest.mark.parametrize(
    ("numeral", "max_digits"),
    [("9" * (MAX_DIGITS + 1), MAX_DIGITS), ("1,234", 3), ("12.34", 3), ("1" * 5000, MAX_DIGITS)],
)
def test_a_numeral_over_the_digit_cap_reads_as_none(numeral: str, max_digits: int) -> None:
    assert convert(numeral, max_digits=max_digits) is None


@pytest.mark.parametrize(
    "numeral", ["", "1.2.3", ",1", "1,", "-1", "1e5", " 1", "١٢x", 12, "1,5", "12,34,5", "1,2345"]
)
def test_a_numeral_that_is_not_plain_digits_is_refused(numeral: object) -> None:
    with pytest.raises(ValueError, match="^contracts/number.py: numeral: .* is not digits"):
        convert(numeral)  # type: ignore[arg-type]


@pytest.mark.parametrize("max_digits", [0, -1, True, "40"])
def test_the_digit_cap_must_be_a_positive_integer(max_digits: object) -> None:
    with pytest.raises(ValueError, match="^contracts/number.py: max_digits: must be a positive"):
        convert("1", max_digits=max_digits)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("1200"), "1200"),
        (Decimal("1.2E+3"), "1200"),
        (Decimal("5.000"), "5"),
        (Decimal("-0.0"), "-0"),
        (Decimal("0.50"), "0.5"),
        (Decimal("12.3400"), "12.34"),
        (Decimal("1" + "0" * 50), "1" + "0" * 50),
        (Decimal("1" * 60 + ".5"), "1" * 60 + ".5"),
        (Decimal("1E+100"), "1E+100"),
        (Decimal("1.50E+90"), "1.5E+90"),
    ],
)
def test_a_read_value_is_normalized_at_full_precision(value: Decimal, text: str) -> None:
    with localcontext(prec=5):
        assert str(normalize(value)) == text
    assert PRECISION == 2 * MAX_DIGITS


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity"), 3, "1"])
def test_only_a_finite_decimal_is_normalized(value: object) -> None:
    with pytest.raises(ValueError, match="^contracts/number.py: value: must be a finite Decimal"):
        normalize(value)  # type: ignore[arg-type]


SIGN = re.compile(r"(?<![0-9A-Za-z])-$")
WORD = re.compile(r"\babout\s+$")


def test_a_search_looks_only_at_the_window_before_the_end() -> None:
    text = "about " + "x" * (WINDOW - 6) + " 5"
    assert search(WORD, "about 5", 6) is not None
    assert search(WORD, text, len(text) - 1) is None
    assert search(WORD, "about    5", 9, window=3) is None
    found = search(WORD, "it is about 5", 12, window=6)
    assert found is not None and found.span() == (6, 12)


def test_a_search_still_sees_the_character_before_the_window() -> None:
    assert search(SIGN, "a-5", 2, window=1) is None
    assert search(SIGN, " -5", 2, window=1) is not None
    assert search(SIGN, "-5", 1) is not None
    assert search(SIGN, "5", 0) is None


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (("-$", "-5", 1), "pattern: give a compiled pattern"),
        ((SIGN, b"-5", 1), "pattern: give a compiled pattern"),
        ((SIGN, "-5", 3), "end: must be a position in the text"),
        ((SIGN, "-5", -1), "end: must be a position in the text"),
        ((SIGN, "-5", True), "end: must be a position in the text"),
    ],
)
def test_a_search_needs_a_pattern_text_and_position(
    arguments: tuple[object, object, object], message: str
) -> None:
    with pytest.raises(ValueError, match=f"^contracts/number.py: {message}"):
        search(*arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize("window", [0, True, 1.5])
def test_the_search_window_must_be_a_positive_integer(window: object) -> None:
    with pytest.raises(ValueError, match="^contracts/number.py: window: must be a positive"):
        search(SIGN, "-5", 1, window=window)  # type: ignore[arg-type]


def test_a_long_text_is_searched_in_linear_time() -> None:
    text = "about " * 100_000 + "5"
    hits = sum(search(WORD, text, end) is not None for end in range(0, len(text), 7))
    assert hits > 0
