from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from tystio.agent.contracts import Money

MAX_TEXT = 128
MAX_DIGITS = 30
LATEST = date(9000, 12, 31)


def require_text(module: str, field: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{module}: {field}: must be non-empty text")
    if len(value) > MAX_TEXT:
        raise ValueError(f"{module}: {field}: must be at most {MAX_TEXT} characters")
    return value


def require_date(module: str, field: str, value: object) -> date:
    if isinstance(value, str):
        try:
            day = date.fromisoformat(require_text(module, field, value).strip())
        except ValueError:
            raise ValueError(f"{module}: {field}: {value!r} is not an ISO 8601 date") from None
    elif isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):
        day = value
    else:
        raise ValueError(f"{module}: {field}: must be a date or ISO 8601 text")
    if day > LATEST:
        raise ValueError(f"{module}: {field}: must not be after {LATEST}")
    return day


def _amount(module: str, field: str, value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        raise ValueError(f"{module}: {field}: must be a Decimal, an int or decimal text")
    try:
        number = Decimal(require_text(module, field, value) if isinstance(value, str) else value)
    except InvalidOperation:
        raise ValueError(f"{module}: {field}: {value!r} is not a decimal number") from None
    if not number.is_finite() or number < 0 or len(number.as_tuple().digits) > MAX_DIGITS:
        raise ValueError(
            f"{module}: {field}: must be a finite amount of at least 0 "
            f"with at most {MAX_DIGITS} digits"
        )
    if number.adjusted() > MAX_DIGITS:
        raise ValueError(f"{module}: {field}: must be below 1E+{MAX_DIGITS}")
    return number


def require_money(module: str, field: str, value: object) -> Money:
    """A ``Money``, or an object with ``amount`` (decimal text) and ``currency``."""
    if isinstance(value, Money):
        return Money(_amount(module, f"{field}.amount", value.amount), value.currency)
    if not isinstance(value, Mapping):
        raise ValueError(f"{module}: {field}: must be Money or an object with amount and currency")
    amount = _amount(module, f"{field}.amount", value.get("amount"))
    currency = require_text(module, f"{field}.currency", value.get("currency"))
    try:
        return Money(amount, currency)
    except ValueError:
        raise ValueError(
            f"{module}: {field}.currency: {currency!r} must be an ISO 4217 code such as KRW"
        ) from None
