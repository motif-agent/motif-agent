import re
from decimal import Decimal

MODULE = "packs/dart/amount.py"
EMPTY = frozenset({"", "-"})
AMOUNT = re.compile(r"^-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")


def parse(text: str | None) -> Decimal | None:
    """``None`` for a missing amount (``-``, empty or absent), which is not zero."""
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
