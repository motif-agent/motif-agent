"""個人番号 and 法人番号 by their check digits; a number that passes may not have been issued."""

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, get_args

from motif.agent.contracts import Validation
from motif.packs.jp._shared.digits import ascii_digits
from motif.packs.jp._shared.limits import running_text, value_text

MODULE = "packs/jp/identifier.py"
Kind = Literal["individual", "corporate"]
KINDS: tuple[str, ...] = get_args(Kind)
SEPARATORS = re.compile(r"[-－\s]")
LENGTHS = MappingProxyType({"individual": 12, "corporate": 13})
NAMES = MappingProxyType({"individual": "an individual number", "corporate": "a corporate number"})
INDIVIDUAL_GROUP = 4
INDIVIDUAL_WEIGHTS = (2, 3, 4, 5, 6, 7, 2, 3, 4, 5, 6)
INDIVIDUAL_MODULUS = 11
CORPORATE_WEIGHTS = (1, 2)
CORPORATE_MODULUS = 9
VISIBLE = 4
HIDDEN = "*"
FOUND = re.compile(
    r"(?<![0-9-－])(?:(?P<individual>[0-9]{4}(?P<gap>[-－ ]?)[0-9]{4}(?P=gap)[0-9]{4})"
    r"|(?P<corporate>[0-9]{13}))(?![0-9-－])"
)


@dataclass(frozen=True)
class Identifier:
    kind: Kind
    value: str
    valid: bool
    start: int
    end: int


def _individual_check(body: str) -> int:
    """11 minus the weighted sum mod 11, or 0 when that remainder is 0 or 1."""
    total = sum(
        int(digit) * weight
        for digit, weight in zip(reversed(body), INDIVIDUAL_WEIGHTS, strict=True)
    )
    remainder = total % INDIVIDUAL_MODULUS
    return 0 if remainder <= 1 else INDIVIDUAL_MODULUS - remainder


def _corporate_check(body: str) -> int:
    """9 minus the sum, weighted 1 and 2 from the right, mod 9 (法人番号の指定等に関する省令)."""
    total = sum(
        int(digit) * CORPORATE_WEIGHTS[index % 2] for index, digit in enumerate(reversed(body))
    )
    return CORPORATE_MODULUS - total % CORPORATE_MODULUS


def _individual(digits: str) -> str | None:
    matches = _individual_check(digits[:-1]) == int(digits[-1])
    return None if matches else "check digit does not match"


def _corporate(digits: str) -> str | None:
    matches = _corporate_check(digits[1:]) == int(digits[0])
    return None if matches else "check digit does not match"


CHECKS = MappingProxyType({"individual": _individual, "corporate": _corporate})


def _formatted(digits: str, kind: str) -> str:
    if kind == "corporate":
        return digits
    starts = range(0, LENGTHS["individual"], INDIVIDUAL_GROUP)
    return " ".join(digits[start : start + INDIVIDUAL_GROUP] for start in starts)


def _digits(value: str, kind: str) -> tuple[str, str | None]:
    if kind not in KINDS:
        raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {list(KINDS)}")
    value = ascii_digits(value_text(MODULE, "value", value))
    digits = SEPARATORS.sub("", value)
    length = LENGTHS[kind]
    if not digits.isascii() or not digits.isdigit() or len(digits) != length:
        return value.strip(), f"{NAMES[kind]} has {length} digits"
    return digits, None


def validate(value: str, kind: Kind) -> Validation:
    """Hyphens and spaces are ignored; 個人番号 is given as 4-4-4 digits, 法人番号 as 13 digits."""
    digits, problem = _digits(value, kind)
    if problem is not None:
        return Validation(False, digits, problem)
    reason = CHECKS[kind](digits)
    return Validation(reason is None, _formatted(digits, kind), reason)


def mask(value: str, kind: Kind) -> str:
    """All but the last four digits hidden, whether or not the check digit matches."""
    digits, problem = _digits(value, kind)
    if problem is not None:
        raise ValueError(f"{MODULE}: value: {problem}")
    hidden = HIDDEN * (len(digits) - VISIBLE) + digits[-VISIBLE:]
    return _formatted(hidden, kind)


def detect(text: str) -> tuple[Identifier, ...]:
    """Grouped 個人番号 are given with their check; unseparated numbers only when they pass it."""
    text = running_text(MODULE, "text", text)
    view = ascii_digits(text)
    found: list[Identifier] = []
    for match in FOUND.finditer(view):
        kind: Kind = "corporate" if match.lastgroup == "corporate" else "individual"
        checked = validate(match.group(), kind)
        if checked.valid or match.group("gap"):
            found.append(Identifier(kind, checked.value, checked.valid, match.start(), match.end()))
    return tuple(found)


__all__ = ["KINDS", "Identifier", "Kind", "detect", "mask", "validate"]
