from typing import TypeGuard


def is_count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def require_count(module: str, field: str, value: object, *, at_least: int = 0) -> int:
    """An integer (not a bool) of at least ``at_least``."""
    if not is_count(value) or value < at_least:
        raise ValueError(f"{module}: {field}: must be at least {at_least}")
    return value


def require_text(module: str, field: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{module}: {field}: must be a string")
    return value


def is_nonempty_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def require_nonempty_text(
    module: str, field: str, value: object, *, error: type[Exception] = ValueError
) -> str:
    """A string with at least one character that is not white space."""
    if not is_nonempty_text(value):
        raise error(f"{module}: {field}: must be a non-empty string")
    return value


def require_flag(module: str, field: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{module}: {field}: must be True or False")
    return value


__all__ = [
    "is_count",
    "is_nonempty_text",
    "require_count",
    "require_flag",
    "require_nonempty_text",
    "require_text",
]
