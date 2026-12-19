"""An amount fits ISO 20022 and its currency: not negative, 18 digits, the currency's places."""

from decimal import Decimal, InvalidOperation

from tystio.agent.contracts import Validation
from tystio.packs.iso20022 import currency as currencies

MODULE = "packs/iso20022/amount.py"
MAX_TEXT = 64
MAX_DIGITS = 18


def _number(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        raise ValueError(f"{MODULE}: value: must be a Decimal, an int or decimal text")
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise ValueError(f"{MODULE}: value: longer than {MAX_TEXT} characters")
    try:
        number = Decimal(value.strip() if isinstance(value, str) else value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def validate(value: Decimal | int | str, currency: str) -> Validation:
    """A valid amount is given back with exactly the currency's decimal places, such as 12.50."""
    code = currencies.validate(currency)
    number = _number(value)
    shown = str(value).strip()
    if number is None:
        return Validation(False, shown, "not a decimal number")
    if not code.valid:
        return Validation(False, shown, f"currency {code.value}: {code.reason}")
    places = currencies.MINOR_UNITS[code.value]
    if number < 0:
        return Validation(False, shown, "an ISO 20022 amount is not negative")
    if _fraction(number) > places:
        return Validation(False, shown, f"{code.value} has {places} decimal places")
    if max(number.adjusted() + 1, 1) + places > MAX_DIGITS:
        return Validation(False, shown, f"more than {MAX_DIGITS} digits with {places} places")
    fixed = abs(number).quantize(Decimal(1).scaleb(-places))
    return Validation(True, format(fixed, "f"))


def _fraction(number: Decimal) -> int:
    """The decimal places a finite number needs, trailing zeros ignored."""
    return max(-int(number.normalize().as_tuple().exponent), 0)


__all__ = ["validate"]
