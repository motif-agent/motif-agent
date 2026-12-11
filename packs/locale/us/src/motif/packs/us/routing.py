"""ABA routing transit numbers: a Federal Reserve routing symbol and the 3-7-1 check digit."""

import re

from motif.agent.contracts import Validation
from motif.packs.us._shared.digits import ascii_digits
from motif.packs.us._shared.limits import value_text

MODULE = "packs/us/routing.py"
SEPARATORS = re.compile(r"[-－\s]")
LENGTH = 9
WEIGHTS = (3, 7, 1, 3, 7, 1, 3, 7, 1)
PREFIX = slice(0, 2)
PREFIXES = re.compile(r"0[1-9]|1[0-2]|2[1-9]|3[0-2]|6[1-9]|7[0-2]|80")


def validate(value: str) -> Validation:
    """Prefixes 01-12, 21-32, 61-72 and 80 only; a valid number may not belong to a bank."""
    value = ascii_digits(value_text(MODULE, "value", value))
    digits = SEPARATORS.sub("", value)
    if not digits.isascii() or not digits.isdigit() or len(digits) != LENGTH:
        return Validation(False, value.strip(), f"a routing number has {LENGTH} digits")
    if PREFIXES.fullmatch(digits[PREFIX]) is None:
        return Validation(False, digits, f"prefix {digits[PREFIX]} is not a routing symbol")
    total = sum(int(digit) * weight for digit, weight in zip(digits, WEIGHTS, strict=True))
    if total % 10:
        return Validation(False, digits, "check digit does not match")
    return Validation(True, digits)


__all__ = ["validate"]
