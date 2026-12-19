"""Amounts in OpenDART rows, such as ``1,234`` or ``-5``; ``-`` or blank is no amount."""

import re
from decimal import Decimal

MODULE = "packs/dart/amount.py"
EMPTY = frozenset({"", "-"})
MAX_TEXT = 64
AMOUNT = re.compile(r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")


def parse(text: str | None) -> Decimal | None:
    """``None`` for a missing amount (``-``, empty or absent), which is not zero."""
    if text is None:
        return None
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: amount: {text!r} is not text")
    stripped = text.strip()
    if stripped in EMPTY:
        return None
    if len(stripped) > MAX_TEXT or not AMOUNT.fullmatch(stripped):
        raise ValueError(f"{MODULE}: amount: {text!r} is not an amount")
    return Decimal(stripped.replace(",", ""))


__all__ = ["parse"]
