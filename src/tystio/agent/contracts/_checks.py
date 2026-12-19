from datetime import date, datetime
from decimal import Decimal

from tystio.agent.kernel.checks import require_count, require_nonempty_text


def require_span(module: str, text: object, start: object, end: object) -> None:
    require_nonempty_text(module, "text", text)
    first = require_count(module, "start", start)
    last = require_count(module, "end", end)
    if first > last:
        raise ValueError(f"{module}: span: start {first} is after end {last}")


def require_decimal(module: str, field: str, value: object) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{module}: {field}: must be a finite Decimal")
    return value


def require_date(module: str, field: str, value: object) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(f"{module}: {field}: must be a date")
    return value
