from decimal import Decimal

import pytest

from tystio.agent.contracts import Validation
from tystio.packs.iso20022 import amount, currency


def test_minor_units_follow_iso_4217() -> None:
    units = currency.MINOR_UNITS
    assert (units["EUR"], units["JPY"], units["KRW"], units["KWD"], units["CLF"]) == (
        2,
        0,
        0,
        3,
        4,
    )
    with pytest.raises(TypeError):
        units["XXX"] = 2  # type: ignore[index]


@pytest.mark.parametrize(("given", "value"), [("EUR", "EUR"), (" usd ", "USD"), ("jpy", "JPY")])
def test_known_currencies_pass_in_capitals(given: str, value: str) -> None:
    assert currency.validate(given) == Validation(True, value)


@pytest.mark.parametrize(
    ("given", "reason"),
    [
        ("XAU", "XAU is not a currency in the minor units table"),
        ("EURO", "not three letters"),
        ("E1R", "not three letters"),
        ("ÉUR", "not three letters"),
    ],
)
def test_unknown_or_malformed_codes_fail(given: str, reason: str) -> None:
    result = currency.validate(given)
    assert (result.valid, result.reason) == (False, reason)


def test_currency_codes_must_be_short_text() -> None:
    with pytest.raises(ValueError, match="^packs/iso20022/currency.py: code: must be a string"):
        currency.validate(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="^packs/iso20022/currency.py: code: must be a string"):
        currency.validate("E" * 257)


@pytest.mark.parametrize(
    ("given", "code", "value"),
    [
        ("12.5", "EUR", "12.50"),
        (Decimal("12.500"), "EUR", "12.50"),
        (1000, "JPY", "1000"),
        ("1.234", "kwd", "1.234"),
        ("0", "EUR", "0.00"),
        ("9999999999999999.99", "EUR", "9999999999999999.99"),
    ],
)
def test_amounts_within_the_currency_places_pass_at_those_places(
    given: Decimal | int | str, code: str, value: str
) -> None:
    assert amount.validate(given, code) == Validation(True, value)


@pytest.mark.parametrize(
    ("given", "code", "reason"),
    [
        ("12.505", "EUR", "EUR has 2 decimal places"),
        ("1.5", "JPY", "JPY has 0 decimal places"),
        ("-1.00", "EUR", "an ISO 20022 amount is not negative"),
        ("99999999999999999.00", "EUR", "more than 18 digits with 2 places"),
        ("1e999999", "EUR", "more than 18 digits with 2 places"),
        ("twelve", "EUR", "not a decimal number"),
        ("NaN", "EUR", "not a decimal number"),
        ("Infinity", "EUR", "not a decimal number"),
        ("12.50", "XAU", "currency XAU: XAU is not a currency in the minor units table"),
    ],
)
def test_amounts_that_do_not_fit_fail_with_a_reason(given: str, code: str, reason: str) -> None:
    assert amount.validate(given, code) == Validation(False, given, reason)


@pytest.mark.parametrize("given", [1.5, True, None, "1" * 65])
def test_amount_inputs_must_be_decimals_ints_or_short_text(given: object) -> None:
    with pytest.raises(ValueError, match="^packs/iso20022/amount.py: value: "):
        amount.validate(given, "EUR")  # type: ignore[arg-type]
