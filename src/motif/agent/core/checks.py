from collections.abc import Callable
from typing import Any, TypeGuard, cast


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


class DeclarationError(TypeError, ValueError):
    """An extension declares an optional member with a value of the wrong type."""


def declared_member[Declared](
    module: str, owner: object, member: str, *, kind: type[Declared], need: str
) -> Declared | None:
    """The declared member; None when absent or None; refused unless of ``kind`` (bool exactly)."""
    value = getattr(owner, member, None)
    if value is None:
        return None
    exact = type(value) is bool if kind is bool else isinstance(value, kind)
    if not exact or (kind is int and isinstance(value, bool)):
        raise DeclarationError(
            f"{module}: {member}: {type(owner).__name__} declares {member}, which must be {need}"
        )
    return cast("Declared", value)


def declared_callable(module: str, owner: object, member: str) -> Callable[..., Any] | None:
    """The method ``owner`` declares as ``member``, None when absent, refused when not callable."""
    value = getattr(owner, member, None)
    if value is None:
        return None
    if not callable(value):
        raise DeclarationError(
            f"{module}: {member}: {type(owner).__name__} declares {member}, which must be a method"
        )
    return cast("Callable[..., Any]", value)


__all__ = [
    "DeclarationError",
    "declared_member",
    "declared_callable",
    "is_count",
    "is_nonempty_text",
    "require_count",
    "require_flag",
    "require_nonempty_text",
    "require_text",
]
