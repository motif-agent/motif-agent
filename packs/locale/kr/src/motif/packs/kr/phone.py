"""Korean telephone numbers by the prefixes of the 전기통신번호관리세칙 numbering plan."""

import re
from types import MappingProxyType

from motif.agent.contracts import Validation
from motif.packs.kr._shared.digits import ascii_digits
from motif.packs.kr._shared.limits import value_text

MODULE = "packs/kr/phone.py"
SEPARATORS = re.compile(r"[-.\s()]")
AREA_CODES = (
    "02",
    "031",
    "032",
    "033",
    "041",
    "042",
    "043",
    "044",
    "051",
    "052",
    "053",
    "054",
    "055",
    "061",
    "062",
    "063",
    "064",
)
SAFE_CODES = (
    "0502",
    "0503",
    "0504",
    "0505",
    "0506",
    "0507",
    "0508",
)
PREFIXES: MappingProxyType[str, tuple[int, ...]] = MappingProxyType(
    {
        "010": (8,),
        **dict.fromkeys(("011", "016", "017", "018", "019"), (7, 8)),
        "070": (8,),
        "080": (7,),
        "060": (7, 8),
        **dict.fromkeys(SAFE_CODES, (7, 8)),
        **dict.fromkeys(AREA_CODES, (7, 8)),
    }
)
REPRESENTATIVE = re.compile(r"^1[568][0-9]{6}$")
COUNTRY_CODE = "+82"
INTERNATIONAL_CODE = "0082"
LINE_DIGITS = 4


def _digits(text: str) -> str:
    digits = SEPARATORS.sub("", text)
    if digits.startswith(COUNTRY_CODE):
        rest = digits[len(COUNTRY_CODE) :]
        digits = rest if rest.startswith("0") else "0" + rest
    elif digits.startswith(INTERNATIONAL_CODE):
        digits = "0" + digits[len(INTERNATIONAL_CODE) :].removeprefix("0")
    return digits


def _formatted(digits: str) -> str | None:
    if REPRESENTATIVE.fullmatch(digits):
        return f"{digits[:LINE_DIGITS]}-{digits[LINE_DIGITS:]}"
    for prefix in sorted(PREFIXES, key=len, reverse=True):
        rest = digits[len(prefix) :]
        if digits.startswith(prefix) and len(rest) in PREFIXES[prefix] and rest.isdigit():
            middle = len(rest) - LINE_DIGITS
            return f"{prefix}-{rest[:middle]}-{rest[middle:]}"
    return None


def validate(text: str) -> Validation:
    """Mobile, area, 070, 080, 060, 050x and 15xx/16xx/18xx numbers; a valid one may be unused."""
    text = value_text(MODULE, "text", text)
    text = ascii_digits(text)
    digits = _digits(text)
    formatted = _formatted(digits) if digits.isascii() and digits.isdigit() else None
    if formatted is None:
        return Validation(False, text.strip(), "not a Korean telephone number")
    return Validation(True, formatted)


def normalize(text: str) -> str:
    checked = validate(text)
    if not checked.valid:
        raise ValueError(f"{MODULE}: text: {text!r} is {checked.reason}")
    return checked.value


__all__ = ["normalize", "validate"]
