"""NANP telephone numbers: an area code and an exchange that start 2-9 and are not N11."""

import re
from dataclasses import dataclass

from motif.agent.contracts import Validation
from motif.packs.us._shared.digits import ascii_digits
from motif.packs.us._shared.limits import value_text

MODULE = "packs/us/phone.py"
SEPARATORS = re.compile(r"[-－.\s()（）]")
NUMBER = re.compile(r"(?:\+?1)?([2-9][0-8][0-9])([2-9][0-9]{2})([0-9]{4})")
SERVICE = re.compile(r"[2-9]11")
COUNTRY_CODE = "+1"


@dataclass(frozen=True)
class Phone:
    """``value`` is the number in E.164, such as +12025550123."""

    area: str
    exchange: str
    line: str
    value: str


def _parsed(text: str) -> Phone | None:
    found = NUMBER.fullmatch(SEPARATORS.sub("", text))
    if found is None or any(SERVICE.fullmatch(code) for code in found.groups()[:2]):
        return None
    area, exchange, line = found.groups()
    return Phone(area, exchange, line, COUNTRY_CODE + area + exchange + line)


def _checked(text: str) -> tuple[str, Phone | None]:
    text = ascii_digits(value_text(MODULE, "text", text))
    return text, _parsed(text)


def validate(text: str) -> Validation:
    """Area codes in the N9X expansion range are refused; the value is (202) 555-0123."""
    text, phone = _checked(text)
    if phone is None:
        return Validation(False, text.strip(), "not a NANP telephone number")
    return Validation(True, f"({phone.area}) {phone.exchange}-{phone.line}")


def parse(text: str) -> Phone:
    text, phone = _checked(text)
    if phone is None:
        raise ValueError(f"{MODULE}: text: {text!r} is not a NANP telephone number")
    return phone


def format(text: str, *, international: bool = False) -> str:
    """Domestic (202) 555-0123, or +1 202-555-0123."""
    phone = parse(text)
    if international:
        return f"{COUNTRY_CODE} {phone.area}-{phone.exchange}-{phone.line}"
    return f"({phone.area}) {phone.exchange}-{phone.line}"


__all__ = ["Phone", "format", "parse", "validate"]
