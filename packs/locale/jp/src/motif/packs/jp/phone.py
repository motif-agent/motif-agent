"""Japanese telephone numbers by the prefixes of the 電気通信番号計画."""

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from motif.agent.contracts import Validation
from motif.packs.jp._shared.digits import ascii_digits
from motif.packs.jp._shared.limits import value_text

MODULE = "packs/jp/phone.py"
Kind = Literal["mobile", "landline", "internet", "freephone", "unified"]
SEPARATORS = re.compile(r"[-.\s()（）－‐‑–—―−ー]+")
COUNTRY_CODE = "+81"
TRUNK = "0"
SERVICES: MappingProxyType[str, tuple[Kind, tuple[int, ...]]] = MappingProxyType(
    {
        **dict.fromkeys(("070", "080", "090"), ("mobile", (3, 4, 4))),
        "050": ("internet", (3, 4, 4)),
        "0120": ("freephone", (4, 3, 3)),
        "0800": ("freephone", (4, 3, 4)),
        "0570": ("unified", (4, 3, 3)),
    }
)
PREFIXES = tuple(sorted(SERVICES, key=len, reverse=True))
UNCOVERED = ("0180", "0990")
LANDLINE_DIGITS = 10
LOCAL_DIGITS = 6
SUBSCRIBER_DIGITS = 4
GROUPS = 3
AREA_LENGTHS = range(2, 6)
WHOLE_AREAS = ("03", "06")
WHOLE_AREA_LAYOUT = (2, 4, 4)
TWO_DIGIT_AREAS = ("03", "04", "06")
AFTER_TRUNK = slice(1, 3)
PLUS = MappingProxyType(str.maketrans("＋", "+"))


@dataclass(frozen=True)
class Phone:
    """``value`` is E.164; ``national`` is None for a landline whose area code length is unknown."""

    kind: Kind
    value: str
    national: str | None


def _groups(text: str) -> list[str] | None:
    groups = [group for group in SEPARATORS.split(text.strip()) if group]
    if groups and groups[0].startswith(COUNTRY_CODE):
        rest = groups[0][len(COUNTRY_CODE) :]
        groups = ([rest] if rest else []) + groups[1:]
        if groups and groups[0] == TRUNK:
            groups = groups[1:]
        if groups and not groups[0].startswith(TRUNK):
            groups[0] = TRUNK + groups[0]
    if not groups or not all(group.isascii() and group.isdigit() for group in groups):
        return None
    return groups


def _joined(digits: str, layout: tuple[int, ...]) -> str:
    pieces, position = [], 0
    for size in layout:
        pieces.append(digits[position : position + size])
        position += size
    return "-".join(pieces)


def _area_layout(digits: str, groups: list[str]) -> tuple[int, ...] | None:
    # Why: no longer area code starts with 03 or 06, but 04 shares its start with 042 to 049
    if digits.startswith(WHOLE_AREAS):
        return WHOLE_AREA_LAYOUT
    sizes = tuple(map(len, groups))
    if len(sizes) != GROUPS or sizes[-1] != SUBSCRIBER_DIGITS:
        return None
    if sizes[0] not in AREA_LENGTHS or sizes[0] + sizes[1] != LOCAL_DIGITS:
        return None
    if (sizes[0] == 2) != (groups[0] in TWO_DIGIT_AREAS):
        return None
    return sizes


def _landline(digits: str) -> bool:
    # Why: 00 is the international prefix and 0A0 numbers (020 to 090) are not geographic
    return (
        len(digits) == LANDLINE_DIGITS
        and digits[0] == TRUNK
        and TRUNK not in digits[AFTER_TRUNK]
        and not digits.startswith((*UNCOVERED, *SERVICES))
    )


def _read(text: str) -> Phone | None:
    groups = _groups(ascii_digits(text).translate(PLUS))
    if groups is None:
        return None
    digits = "".join(groups)
    value = COUNTRY_CODE + digits[1:]
    for prefix in PREFIXES:
        kind, layout = SERVICES[prefix]
        if digits.startswith(prefix) and len(digits) == sum(layout):
            return Phone(kind, value, _joined(digits, layout))
    if not _landline(digits):
        return None
    area = _area_layout(digits, groups)
    return Phone("landline", value, None if area is None else _joined(digits, area))


def validate(text: str) -> Validation:
    """Mobile, landline, 050, 0120, 0800 and 0570 numbers, given in E.164; one may be unused."""
    text = value_text(MODULE, "text", text)
    found = _read(text)
    if found is None:
        return Validation(False, ascii_digits(text).strip(), "not a Japanese telephone number")
    return Validation(True, found.value)


def parse(text: str) -> Phone:
    text = value_text(MODULE, "text", text)
    found = _read(text)
    if found is None:
        raise ValueError(f"{MODULE}: text: {text!r} is not a Japanese telephone number")
    return found


def format(text: str) -> str:
    """The hyphenated form; a landline outside 03 and 06 needs the caller to set its area apart."""
    found = parse(text)
    if found.national is None:
        raise ValueError(
            f"{MODULE}: text: {text!r} needs its area code set apart, such as 045-123-4567"
        )
    return found.national


__all__ = ["Kind", "Phone", "format", "parse", "validate"]
