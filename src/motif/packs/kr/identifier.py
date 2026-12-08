"""Korean identification numbers: 주민·외국인등록번호, 사업자등록번호, 법인등록번호.

Checks are on the number's format only. A number that passes was not looked up anywhere and
may not have been issued.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, get_args

from motif.agent.contracts import Validation

MODULE = "packs/kr/identifier.py"
Kind = Literal["resident", "business", "corporate"]
KINDS: tuple[str, ...] = get_args(Kind)
SEPARATORS = re.compile(r"[-\s]")
LENGTHS = {"resident": 13, "business": 10, "corporate": 13}
LAYOUTS = {"resident": (6, 7), "business": (3, 2, 5), "corporate": (6, 7)}
BUSINESS_WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)
# The seventh digit of a resident number gives the century of birth: 1, 2 (5, 6 for foreign
# residents) for the 1900s and 3, 4 (7, 8) for the 2000s. 9 and 0, for the 1800s, are left out
# so that a corporate number, whose seventh digit is usually 0, is not read as one.
CENTURIES = dict.fromkeys("1256", 1900) | dict.fromkeys("3478", 2000)
FOUND = re.compile(
    r"(?<![\d-])(?:(?P<resident>\d{6}-\d{7})|(?P<business>\d{3}-\d{2}-\d{5}))(?![\d-])"
)


@dataclass(frozen=True)
class Identifier:
    """An identification number found in text, with whether its format checks out."""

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
    # Numbers issued since October 2020 have no check digit, so only the birth date and the
    # gender digit are checked.
    century = CENTURIES.get(digits[6])
    if century is None:
        return f"gender digit {digits[6]} is not one in use"
    try:
        date(century + int(digits[:2]), int(digits[2:4]), int(digits[4:6]))
    except ValueError:
        return f"birth date {digits[:6]} does not exist"
    return None


CHECKS = {"resident": _resident, "business": _business, "corporate": _corporate}


def validate(value: str, kind: Kind) -> Validation:
    """Check a number's format. Hyphens and spaces are ignored; the result gives the
    standard hyphenated form."""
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


def detect(text: str) -> tuple[Identifier, ...]:
    """Find hyphenated resident and business numbers in text, each with its check.

    A 13-digit number with a hyphen after six digits is reported as a resident number when
    its seventh digit is a gender digit and as a corporate number otherwise.
    """
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    found: list[Identifier] = []
    for match in FOUND.finditer(text):
        kind: Kind = "business" if match.lastgroup == "business" else "resident"
        if kind == "resident" and match.group()[7] not in CENTURIES:
            kind = "corporate"
        checked = validate(match.group(), kind)
        found.append(Identifier(kind, checked.value, checked.valid, match.start(), match.end()))
    return tuple(found)


__all__ = ["KINDS", "Identifier", "Kind", "detect", "validate"]
