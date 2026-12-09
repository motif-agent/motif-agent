from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime
from decimal import (
    ROUND_HALF_UP,
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

MODULE = "packs/finance/_common.py"

PRECISION = 50
MONTHS_PER_YEAR = 12
MAX_MONTHS = 1200
MAX_PLACES = 12
MAX_DIGITS = 50
MAX_EXPONENT = 100
MAX_TEXT = 128
MAX_FLOWS = 1000


def bounded(module: str, field: str, number: Decimal) -> Decimal:
    if not number.is_finite():
        raise ValueError(f"{module}: {field}: must be finite")
    if len(number.as_tuple().digits) > MAX_DIGITS or abs(number.adjusted()) > MAX_EXPONENT:
        raise ValueError(
            f"{module}: {field}: must have at most {MAX_DIGITS} significant digits and a "
            f"magnitude from 1E-{MAX_EXPONENT} to 1E+{MAX_EXPONENT}"
        )
    return number


def require_amount(module: str, field: str, value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        raise ValueError(f"{module}: {field}: must be a Decimal, an int or decimal text")
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise ValueError(f"{module}: {field}: must be at most {MAX_TEXT} characters")
    try:
        number = Decimal(value.strip() if isinstance(value, str) else value)
    except InvalidOperation:
        raise ValueError(f"{module}: {field}: {value!r} is not a decimal number") from None
    return bounded(module, field, number)


def require_principal(module: str, value: object) -> Decimal:
    principal = require_amount(module, "principal", value)
    if principal < 0:
        raise ValueError(f"{module}: principal: must not be negative")
    return principal


def require_rate(module: str, field: str, value: object) -> Decimal:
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
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{module}: {field}: {value!r} must be one of {list(choices)}")
    return value


def require_date(module: str, field: str, value: object) -> date:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{module}: {field}: {value!r} is not an ISO 8601 date") from None
    if isinstance(value, datetime):
        return value.date()
    if not isinstance(value, date):
        raise ValueError(f"{module}: {field}: must be a date or ISO 8601 text")
    return value


def require_flows(module: str, value: object) -> tuple[Decimal, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence) or not value:
        raise ValueError(f"{module}: flows: must be a non-empty list of amounts")
    if len(value) > MAX_FLOWS:
        raise ValueError(f"{module}: flows: must be at most {MAX_FLOWS} amounts")
    return tuple(
        require_amount(module, f"flows[{index}]", item) for index, item in enumerate(value)
    )


@contextmanager
def arithmetic(module: str, field: str) -> Iterator[None]:
    """Decimal signals inside become ``ValueError`` naming ``field``."""
    with localcontext(prec=PRECISION) as context:
        for signal in (InvalidOperation, DivisionByZero, Overflow):
            context.traps[signal] = True
        try:
            yield
        except DecimalException as error:
            raise ValueError(
                f"{module}: {field}: out of range for decimal arithmetic ({type(error).__name__})"
            ) from None


def rounded(value: Decimal, places: int) -> Decimal:
    with localcontext(prec=PRECISION):
        try:
            return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP) + 0
        except InvalidOperation:
            raise ValueError(
                f"{MODULE}: amount: {value} has too many digits for {places} "
                f"decimal places (at most {PRECISION} digits)"
            ) from None


def discounted(rate: Decimal, flows: Sequence[Decimal]) -> Decimal:
    with localcontext(prec=PRECISION):
        factor = 1 + rate
        return sum((flow / factor**t for t, flow in enumerate(flows)), Decimal(0))
