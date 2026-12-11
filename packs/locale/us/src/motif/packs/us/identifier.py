"""Format checks only: a number that passes may not have been issued."""

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, get_args

from motif.agent.contracts import Validation
from motif.packs.us._shared.digits import ascii_digits
from motif.packs.us._shared.limits import running_text, value_text

MODULE = "packs/us/identifier.py"
Kind = Literal["social", "taxpayer", "employer"]
KINDS: tuple[Kind, ...] = get_args(Kind)
SEPARATORS = re.compile(r"[-－\s]")
LENGTH = 9
LAYOUTS = MappingProxyType({"social": (3, 2, 4), "taxpayer": (3, 2, 4), "employer": (2, 7)})
NAMES = MappingProxyType(
    {
        "social": "a Social Security number",
        "taxpayer": "a taxpayer number",
        "employer": "an employer number",
    }
)
AREA = slice(0, 3)
GROUP = slice(3, 5)
SERIAL = slice(5, None)
PREFIX = slice(0, 2)
NEVER_AREAS = frozenset({"000", "666"})
NEVER_GROUP = "00"
NEVER_SERIAL = "0000"
TAXPAYER_AREA = "9"
TAXPAYER_GROUPS = re.compile(r"5[0-9]|6[0-5]|7[0-9]|8[0-8]|9[0-24-9]")
EMPLOYER_PREFIXES = re.compile(
    r"0[1-6]|1[0-6]|2[0-7]|3[0-9]|4[0-8]|5[0-9]|6[0-8]|7[1-7]|8[0-8]|9[0-58-9]"
)
VISIBLE = 4
HIDDEN = "*"
FOUND = re.compile(
    r"(?<![0-9-－])(?:(?P<social>[0-9]{3}[-－][0-9]{2}[-－][0-9]{4})"
    r"|(?P<employer>[0-9]{2}[-－][0-9]{7}))(?![0-9-－])"
)


@dataclass(frozen=True)
class Identifier:
    kind: Kind
    value: str
    valid: bool
    start: int
    end: int


def _formatted(digits: str, kind: Kind) -> str:
    pieces, position = [], 0
    for size in LAYOUTS[kind]:
        pieces.append(digits[position : position + size])
        position += size
    return "-".join(pieces)


def _social(digits: str) -> str | None:
    area = digits[AREA]
    if area in NEVER_AREAS or area.startswith(TAXPAYER_AREA):
        return f"area {area} is never issued"
    if digits[GROUP] == NEVER_GROUP:
        return f"group {NEVER_GROUP} is never issued"
    if digits[SERIAL] == NEVER_SERIAL:
        return f"serial {NEVER_SERIAL} is never issued"
    return None


def _taxpayer(digits: str) -> str | None:
    if not digits.startswith(TAXPAYER_AREA):
        return f"a taxpayer number begins with {TAXPAYER_AREA}"
    if TAXPAYER_GROUPS.fullmatch(digits[GROUP]) is None:
        return f"group {digits[GROUP]} is not one in use for taxpayer numbers"
    return None


def _employer(digits: str) -> str | None:
    if EMPLOYER_PREFIXES.fullmatch(digits[PREFIX]) is None:
        return f"prefix {digits[PREFIX]} is not one the IRS assigns"
    return None


CHECKS = MappingProxyType({"social": _social, "taxpayer": _taxpayer, "employer": _employer})


def _require_kind(kind: object) -> None:
    if kind not in KINDS:
        raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {list(KINDS)}")


def _digits(value: str) -> str | None:
    digits = SEPARATORS.sub("", value)
    return digits if digits.isascii() and digits.isdigit() and len(digits) == LENGTH else None


def validate(value: str, kind: Kind) -> Validation:
    """Hyphens and spaces are ignored; the ranges checked are those never issued or assigned."""
    _require_kind(kind)
    value = ascii_digits(value_text(MODULE, "value", value))
    digits = _digits(value)
    if digits is None:
        return Validation(False, value.strip(), f"{NAMES[kind]} has {LENGTH} digits")
    reason = CHECKS[kind](digits)
    return Validation(reason is None, _formatted(digits, kind), reason)


def mask(value: str, kind: Kind) -> str:
    """All but the last four digits become *, as ***-**-6789; unissued ranges are masked too."""
    _require_kind(kind)
    digits = _digits(ascii_digits(value_text(MODULE, "value", value)))
    if digits is None:
        raise ValueError(f"{MODULE}: value: {NAMES[kind]} has {LENGTH} digits")
    return _formatted(HIDDEN * (LENGTH - VISIBLE) + digits[-VISIBLE:], kind)


def _kind(match: re.Match[str]) -> Kind:
    if match.lastgroup == "employer":
        return "employer"
    return "taxpayer" if match.group().startswith(TAXPAYER_AREA) else "social"


def detect(text: str) -> tuple[Identifier, ...]:
    """Hyphenated numbers only; one in the 9xx area is read as a taxpayer number."""
    text = ascii_digits(running_text(MODULE, "text", text))
    found: list[Identifier] = []
    for match in FOUND.finditer(text):
        kind = _kind(match)
        checked = validate(match.group(), kind)
        found.append(Identifier(kind, checked.value, checked.valid, match.start(), match.end()))
    return tuple(found)


__all__ = ["KINDS", "Identifier", "Kind", "detect", "mask", "validate"]
