"""Amounts as OpenDART writes them: text with thousands commas, a leading minus, or ``-``.

``parse("1,234,567")`` is ``Decimal("1234567")``. ``-`` and an empty field mean no amount and
give ``None``, which is not zero.
"""

import re
from decimal import Decimal

MODULE = "packs/dart/amount.py"
EMPTY = frozenset({"", "-"})
AMOUNT = re.compile(r"^-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")


def parse(text: str | None) -> Decimal | None:
    """Read an amount field; ``None`` for a missing amount (``-``, empty or absent)."""
    if text is None:
        return None
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: amount: {text!r} is not text")
    stripped = text.strip()
    if stripped in EMPTY:
        return None
    if not AMOUNT.fullmatch(stripped):
        raise ValueError(f"{MODULE}: amount: {text!r} is not an amount")
    return Decimal(stripped.replace(",", ""))


__all__ = ["parse"]
