"""Business registration numbers: ten digits, the last a check digit; format checks only."""

import re

from tystio.agent.contracts import Validation

MODULE = "packs/business/number.py"
MAX_TEXT = 32
WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)
CHECK = 9
SEPARATORS = re.compile(r"[-\s]")
DIGITS = re.compile(r"[0-9]{10}")


def _expected(digits: str) -> int:
    total = sum(int(digit) * weight for digit, weight in zip(digits, WEIGHTS, strict=False))
    total += int(digits[CHECK - 1]) * WEIGHTS[-1] // 10
    return (10 - total % 10) % 10


def validate(value: str) -> Validation:
    """Hyphens and spaces are ignored; a number that passes may never have been issued."""
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT:
        raise ValueError(f"{MODULE}: value: give the number as 1 to {MAX_TEXT} characters")
    digits = SEPARATORS.sub("", value)
    if not DIGITS.fullmatch(digits):
        return Validation(False, value.strip(), "a business number has 10 digits")
    if _expected(digits) != int(digits[CHECK]):
        return Validation(False, digits, "check digit does not match")
    return Validation(True, digits)


def normalize(value: str) -> str:
    """The ten digits the service takes; a malformed number or check digit is a ValueError."""
    checked = validate(value)
    if not checked.valid:
        raise ValueError(f"{MODULE}: value: {checked.value!r}: {checked.reason}")
    return checked.value


__all__ = ["normalize", "validate"]
