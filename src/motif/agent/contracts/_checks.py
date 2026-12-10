from datetime import date, datetime
from decimal import Decimal

from motif.agent.core.checks import require_count


def require_span(module: str, text: object, start: object, end: object) -> None:
    if not isinstance(text, str) or not text:
        raise ValueError(f"{module}: text: must be the non-empty source text")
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
