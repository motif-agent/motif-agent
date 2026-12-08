"""Format checks only: a number that passes may not have been issued."""

import re
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Literal, get_args

from motif.agent.contracts import Validation

MODULE = "packs/kr/identifier.py"
Kind = Literal["resident", "business", "corporate"]
KINDS: tuple[str, ...] = get_args(Kind)
SEPARATORS = re.compile(r"[-\s]")
LENGTHS = MappingProxyType({"resident": 13, "business": 10, "corporate": 13})
LAYOUTS = MappingProxyType({"resident": (6, 7), "business": (3, 2, 5), "corporate": (6, 7)})
BUSINESS_WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)
CENTURIES = MappingProxyType(dict.fromkeys("1256", 1900) | dict.fromkeys("3478", 2000))
FOUND = re.compile(
    r"(?<![\d-])(?:(?P<resident>\d{6}-\d{7})|(?P<business>\d{3}-\d{2}-\d{5}))(?![\d-])"
)


@dataclass(frozen=True)
class Identifier:
    kind: Kind
    value: str
    valid: bool
    start: int
    end: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "value": self.value,
            "valid": self.valid,
            "start": self.start,
            "end": self.end,
        }


def _formatted(digits: str, kind: str) -> str:
    pieces, position = [], 0
    for size in LAYOUTS[kind]:
        pieces.append(digits[position : position + size])
        position += size
    return "-".join(pieces)


def _business(digits: str) -> str | None:
    total = sum(
        int(digit) * weight for digit, weight in zip(digits, BUSINESS_WEIGHTS, strict=False)
    )
    total += int(digits[8]) * 5 // 10
    return None if (10 - total % 10) % 10 == int(digits[9]) else "check digit does not match"


def _corporate(digits: str) -> str | None:
    total = sum(
        int(digit) * (1 if index % 2 == 0 else 2) for index, digit in enumerate(digits[:12])
    )
    return None if (10 - total % 10) % 10 == int(digits[12]) else "check digit does not match"


def _resident(digits: str) -> str | None:
    century = CENTURIES.get(digits[6])
    if century is None:
        return f"gender digit {digits[6]} is not one in use"
    try:
        date(century + int(digits[:2]), int(digits[2:4]), int(digits[4:6]))
    except ValueError:
        return f"birth date {digits[:6]} does not exist"
    return None


CHECKS = MappingProxyType({"resident": _resident, "business": _business, "corporate": _corporate})


def validate(value: str, kind: Kind) -> Validation:
    """Hyphens and spaces are ignored; a birth date must exist but may be in the future."""
    if kind not in KINDS:
        raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {list(KINDS)}")
    if not isinstance(value, str):
        raise ValueError(f"{MODULE}: value: must be a string")
    digits = SEPARATORS.sub("", value)
    length = LENGTHS[kind]
    if not digits.isascii() or not digits.isdigit() or len(digits) != length:
        return Validation(False, value.strip(), f"a {kind} number has {length} digits")
    reason = CHECKS[kind](digits)
    return Validation(reason is None, _formatted(digits, kind), reason)


def _kinds(match: re.Match[str]) -> tuple[Kind, ...]:
    if match.lastgroup == "business":
        return ("business",)
    if match.group()[7] not in CENTURIES:
        return ("corporate",)
    if validate(match.group(), "resident").valid and validate(match.group(), "corporate").valid:
        return ("resident", "corporate")
    return ("resident",)


def detect(text: str) -> tuple[Identifier, ...]:
    """A 13-digit number valid both as resident and as corporate is given twice, resident first."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    found: list[Identifier] = []
    for match in FOUND.finditer(text):
        for kind in _kinds(match):
            checked = validate(match.group(), kind)
            found.append(Identifier(kind, checked.value, checked.valid, match.start(), match.end()))
    return tuple(found)


__all__ = ["KINDS", "Identifier", "Kind", "detect", "validate"]
