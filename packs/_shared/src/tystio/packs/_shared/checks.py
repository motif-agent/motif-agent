"""Integer and flag arguments the packs check: a count is an int that is not a bool."""

from typing import TypeGuard


def is_count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def require_count(module: str, field: str, value: object, *, at_least: int = 0) -> int:
    """An integer (not a bool) of at least ``at_least``."""
    if not is_count(value) or value < at_least:
        raise ValueError(f"{module}: {field}: must be at least {at_least}")
    return value


def require_flag(module: str, field: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{module}: {field}: must be True or False")
    return value
