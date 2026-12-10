from calendar import monthrange
from datetime import date, datetime, timedelta

MONTHS_PER_YEAR = 12
MAX_DATE_TEXT = 32
LATEST = date(9000, 12, 31)


def require_date(module: str, field: str, value: object) -> date:
    day = _date(module, field, value)
    if day > LATEST:
        raise ValueError(f"{module}: {field}: must not be after {LATEST}")
    return day


def _date(module: str, field: str, value: object) -> date:
    if isinstance(value, str):
        if len(value) > MAX_DATE_TEXT:
            raise ValueError(f"{module}: {field}: must be at most {MAX_DATE_TEXT} characters")
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            raise ValueError(f"{module}: {field}: {value!r} is not an ISO 8601 date") from None
    if isinstance(value, datetime):
        return value.date()
    if not isinstance(value, date):
        raise ValueError(f"{module}: {field}: must be a date or ISO 8601 text")
    return value


def period_end(start: date, months: int) -> date:
    """The last day of ``months`` counted from the day after ``start`` (Civil Act 157, 160)."""
    first = start + timedelta(days=1)
    index = first.month - 1 + months
    year, month = first.year + index // MONTHS_PER_YEAR, index % MONTHS_PER_YEAR + 1
    last = monthrange(year, month)[1]
    if first.day > last:
        return date(year, month, last)
    return date(year, month, first.day) - timedelta(days=1)
