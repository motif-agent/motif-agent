"""Chinese telephone numbers: 1[3-9] mobile numbers, and landlines behind a 0 area code."""

import re
from dataclasses import dataclass
from typing import Literal

from motif.agent.contracts import Validation
from motif.packs.cn._shared.digits import ascii_digits
from motif.packs.cn._shared.limits import value_text

MODULE = "packs/cn/phone.py"
Kind = Literal["mobile", "landline"]
SEPARATORS = re.compile(r"[-－.\s()（）]")
COUNTRY_CODES = ("+86", "0086")
COUNTRY_CODE = "+86"
MOBILE = re.compile(r"1[3-9][0-9]{9}")
LANDLINE = re.compile(r"(0(?:10|2[0-57-9]))([2-9][0-9]{7})|(0[3-9][0-9]{2})([2-9][0-9]{6,7})")
MOBILE_GROUPS = (slice(0, 3), slice(3, 7), slice(7, None))
LINE_DIGITS = 4
TRUNK = "0"


@dataclass(frozen=True)
class Phone:
    """``area`` keeps its leading 0 and is None for a mobile number; ``value`` is in E.164."""

    kind: Kind
    area: str | None
    number: str
    value: str


def _digits(text: str) -> str:
    digits = SEPARATORS.sub("", text)
    for code in COUNTRY_CODES:
        if digits.startswith(code):
            rest = digits[len(code) :].removeprefix(TRUNK)
            return rest if MOBILE.fullmatch(rest) else TRUNK + rest
    return digits


def _parsed(text: str) -> Phone | None:
    digits = _digits(text)
    if MOBILE.fullmatch(digits):
        return Phone("mobile", None, digits, COUNTRY_CODE + digits)
    found = LANDLINE.fullmatch(digits)
    if found is None:
        return None
    area, number = (part for part in found.groups() if part)
    return Phone("landline", area, number, COUNTRY_CODE + area.removeprefix(TRUNK) + number)


def _groups(phone: Phone) -> list[str]:
    if phone.area is None:
        return [phone.number[part] for part in MOBILE_GROUPS]
    return [phone.area, phone.number[:-LINE_DIGITS], phone.number[-LINE_DIGITS:]]


def _checked(text: str) -> tuple[str, Phone | None]:
    text = ascii_digits(value_text(MODULE, "text", text))
    return text, _parsed(text)


def validate(text: str) -> Validation:
    """Mobile and landline numbers, with or without +86; the value is the domestic form."""
    text, phone = _checked(text)
    if phone is None:
        return Validation(False, text.strip(), "not a Chinese telephone number")
    return Validation(True, " ".join(_groups(phone)))


def parse(text: str) -> Phone:
    text, phone = _checked(text)
    if phone is None:
        raise ValueError(f"{MODULE}: text: {text!r} is not a Chinese telephone number")
    return phone


def format(text: str, *, international: bool = False) -> str:
    """Domestic 138 1234 5678 and 010 1234 5678, or +86 138 1234 5678 and +86 10 1234 5678."""
    groups = _groups(parse(text))
    if not international:
        return " ".join(groups)
    return " ".join([COUNTRY_CODE, groups[0].removeprefix(TRUNK), *groups[1:]])


__all__ = ["Kind", "Phone", "format", "parse", "validate"]
