"""Counts in a length of time or a date shift, read with a language pack's ``number.parse``."""

from collections.abc import Callable
from decimal import Decimal
from typing import Protocol


class Reading(Protocol):
    @property
    def value(self) -> Decimal: ...

    @property
    def exact(self) -> bool: ...


def whole_count(module: str, read: Callable[[str], Reading], text: str, whole: str) -> int:
    """The exact, whole, non-negative number ``read`` finds in ``text``, a part of ``whole``."""
    try:
        reading = read(text)
    except ValueError:
        raise ValueError(f"{module}: text: {whole!r} has no count in {text!r}") from None
    value = reading.value
    if not reading.exact:
        raise ValueError(f"{module}: text: {whole!r} needs an exact count, not {text!r}")
    if value != value.to_integral_value() or value < 0:
        raise ValueError(f"{module}: text: {whole!r} needs whole counts, not {text!r}")
    return int(value)
