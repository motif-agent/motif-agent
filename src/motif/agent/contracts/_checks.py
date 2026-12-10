from datetime import date, datetime
from decimal import Decimal

from motif.agent.core.checks import require_flag as require_flag


def require_span(module: str, text: object, start: object, end: object) -> None:
    if not isinstance(text, str) or not text:
        raise ValueError(f"{module}: text: must be the non-empty source text")
    for field, value in (("start", start), ("end", end)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{module}: {field}: must be a non-negative integer")
    assert isinstance(start, int) and isinstance(end, int)
    if start > end:
        raise ValueError(f"{module}: span: start {start} is after end {end}")


def require_decimal(module: str, field: str, value: object) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{module}: {field}: must be a finite Decimal")
    return value


def require_date(module: str, field: str, value: object) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(f"{module}: {field}: must be a date")
    return value
