"""Format checks only: a number that passes may not have been issued."""

import re
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal, get_args

from motif.agent.contracts import Validation
from motif.packs.cn._shared.digits import ascii_digits
from motif.packs.cn._shared.limits import running_text, value_text

MODULE = "packs/cn/identifier.py"
Kind = Literal["resident", "credit"]
KINDS: tuple[Kind, ...] = get_args(Kind)
SEPARATORS = re.compile(r"[-－\s]")
CREDIT_CHARACTERS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
CREDIT_SHAPE = r"[0-9A-HJ-NPQRTUWXY]{2}[0-9]{6}[0-9A-HJ-NPQRTUWXY]{10}"
SHAPES = MappingProxyType(
    {"resident": re.compile(r"[0-9]{17}[0-9X]"), "credit": re.compile(CREDIT_SHAPE)}
)
SHAPE_REASONS = MappingProxyType(
    {
        "resident": "a resident number has 17 digits and a check digit or X",
        "credit": "a credit code has 18 digits or capital letters other than I, O, S, V and Z",
    }
)
RESIDENT_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
RESIDENT_CHECKS = "10X98765432"
RESIDENT_MODULUS = 11
CREDIT_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
CREDIT_MODULUS = 31
CHECK = 17
BIRTH = slice(6, 14)
BIRTH_PARTS = (slice(6, 10), slice(10, 12), slice(12, 14))
VISIBLE = 4
HIDDEN = "*"
FOUND = re.compile(rf"(?<![0-9A-Za-z])(?:[0-9]{{17}}[0-9Xx]|{CREDIT_SHAPE})(?![0-9A-Za-z])")


@dataclass(frozen=True)
class Identifier:
    kind: Kind
    value: str
    valid: bool
    start: int
    end: int


def _resident(compact: str) -> str | None:
    year, month, day = (int(compact[part]) for part in BIRTH_PARTS)
    try:
        date(year, month, day)
    except ValueError:
        return f"birth date {compact[BIRTH]} does not exist"
    pairs = zip(compact, RESIDENT_WEIGHTS, strict=False)
    total = sum(int(digit) * weight for digit, weight in pairs)
    expected = RESIDENT_CHECKS[total % RESIDENT_MODULUS]
    return None if expected == compact[CHECK] else "check character does not match"


def _credit(compact: str) -> str | None:
    total = sum(
        CREDIT_CHARACTERS.index(character) * weight
        for character, weight in zip(compact, CREDIT_WEIGHTS, strict=False)
    )
    expected = CREDIT_CHARACTERS[-total % CREDIT_MODULUS]
    return None if expected == compact[CHECK] else "check character does not match"


CHECKS = MappingProxyType({"resident": _resident, "credit": _credit})


def _require_kind(kind: object) -> None:
    if kind not in KINDS:
        raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {list(KINDS)}")


def _compact(value: str, kind: Kind) -> str | None:
    compact = SEPARATORS.sub("", value).upper()
    return compact if SHAPES[kind].fullmatch(compact) else None


def validate(value: str, kind: Kind) -> Validation:
    """Hyphens and spaces are ignored and x is read as X; a birth date may be in the future."""
    _require_kind(kind)
    value = ascii_digits(value_text(MODULE, "value", value))
    compact = _compact(value, kind)
    if compact is None:
        return Validation(False, value.strip(), SHAPE_REASONS[kind])
    reason = CHECKS[kind](compact)
    return Validation(reason is None, compact, reason)


def mask(value: str, kind: Kind) -> str:
    """All but the last four characters become *; a wrong check character is masked as well."""
    _require_kind(kind)
    compact = _compact(ascii_digits(value_text(MODULE, "value", value)), kind)
    if compact is None:
        raise ValueError(f"{MODULE}: value: {SHAPE_REASONS[kind]}")
    return HIDDEN * (len(compact) - VISIBLE) + compact[-VISIBLE:]


def _kinds(found: str) -> tuple[Kind, ...]:
    shaped = tuple(kind for kind in KINDS if SHAPES[kind].fullmatch(found.upper()))
    valid = tuple(kind for kind in shaped if validate(found, kind).valid)
    return valid or shaped[:1]


def detect(text: str) -> tuple[Identifier, ...]:
    """Runs of 18 valid as both kinds are given twice, resident first; invalid ones as the first."""
    text = ascii_digits(running_text(MODULE, "text", text))
    found: list[Identifier] = []
    for match in FOUND.finditer(text):
        for kind in _kinds(match.group()):
            checked = validate(match.group(), kind)
            found.append(Identifier(kind, checked.value, checked.valid, match.start(), match.end()))
    return tuple(found)


__all__ = ["KINDS", "Identifier", "Kind", "detect", "mask", "validate"]
