"""Input lengths the packs accept: one value read whole, or running text scanned for values."""

from datetime import date, datetime

MAX_VALUE_LENGTH = 256
MAX_TEXT_LENGTH = 1_000_000


def _checked(module: str, name: str, value: object, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{module}: {name}: must be a string")
    if len(value) > limit:
        raise ValueError(f"{module}: {name}: longer than {limit} characters")
    return value


def value_text(module: str, name: str, value: object) -> str:
    """A string a parse, resolve or validate function reads whole, at most 256 characters."""
    return _checked(module, name, value, MAX_VALUE_LENGTH)


def running_text(module: str, name: str, value: object) -> str:
    """A string an extract, detect or transform function scans, at most 1,000,000 characters."""
    return _checked(module, name, value, MAX_TEXT_LENGTH)


def resolve_text(module: str, expression: object, today: object) -> str | None:
    """The expression a date ``resolve`` reads; ``None`` past 256 characters is for the model."""
    if not isinstance(expression, str):
        raise ValueError(f"{module}: expression: must be a string")
    if not isinstance(today, date) or isinstance(today, datetime):
        raise ValueError(f"{module}: today: must be a date")
    return expression if len(expression) <= MAX_VALUE_LENGTH else None
