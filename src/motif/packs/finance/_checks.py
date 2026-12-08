"""Argument checks shared by the finance modules. Errors start with the calling module."""

from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Working precision for every calculation; results are rounded once, at the end.
PRECISION = 50
MAX_MONTHS = 1200
MAX_PLACES = 12


def require_amount(module: str, field: str, value: object) -> Decimal:
    """A finite Decimal from a Decimal, an int or decimal text. Floats are refused: they
    cannot hold most amounts exactly."""
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        raise ValueError(f"{module}: {field}: must be a Decimal, an int or decimal text")
    try:
        number = Decimal(value.strip() if isinstance(value, str) else value)
    except InvalidOperation:
        raise ValueError(f"{module}: {field}: {value!r} is not a decimal number") from None
    if not number.is_finite():
        raise ValueError(f"{module}: {field}: must be finite")
    return number


def require_principal(module: str, value: object) -> Decimal:
    principal = require_amount(module, "principal", value)
    if principal < 0:
        raise ValueError(f"{module}: principal: must not be negative")
    return principal


def require_rate(module: str, field: str, value: object) -> Decimal:
    """An annual rate as a fraction, from 0 to 1 (0% to 100%)."""
    rate = require_amount(module, field, value)
    if not 0 <= rate <= 1:
        raise ValueError(f"{module}: {field}: must be a fraction from 0 to 1, such as 0.05")
    return rate


def require_months(module: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{module}: months: must be an int")
    if not 1 <= value <= MAX_MONTHS:
        raise ValueError(f"{module}: months: must be from 1 to {MAX_MONTHS}")
    return value


def require_places(module: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_PLACES:
        raise ValueError(f"{module}: places: must be an int from 0 to {MAX_PLACES}")
    return value


def require_choice(module: str, field: str, value: object, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise ValueError(f"{module}: {field}: {value!r} must be one of {list(choices)}")
    assert isinstance(value, str)
    return value


def require_date(module: str, field: str, value: object) -> date:
    """A date, or ISO 8601 text such as 2026-01-31."""
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{module}: {field}: {value!r} is not an ISO 8601 date") from None
    if not isinstance(value, date):
        raise ValueError(f"{module}: {field}: must be a date or ISO 8601 text")
    return value


def require_flows(module: str, value: object) -> tuple[Decimal, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence) or not value:
        raise ValueError(f"{module}: flows: must be a non-empty list of amounts")
    return tuple(
        require_amount(module, f"flows[{index}]", item) for index, item in enumerate(value)
    )


def rounded(value: Decimal, places: int) -> Decimal:
    """``value`` to ``places`` decimals, halves rounded away from zero (ROUND_HALF_UP)."""
    # Adding zero turns a negative zero, such as -0.00, into 0.00.
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP) + 0
