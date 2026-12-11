"""Japanese postal codes (郵便番号): seven digits written NNN-NNNN, often after the mark 〒."""

import re
from dataclasses import dataclass

from motif.agent.contracts import Validation
from motif.packs.jp._shared.digits import ascii_digits
from motif.packs.jp._shared.limits import running_text, value_text

MODULE = "packs/jp/postal.py"
POSTAL_MARKS = ("〒", "〠", "〶")
DIGITS = 7
MARK = rf"[{''.join(POSTAL_MARKS)}]"
CODE = re.compile(rf"{MARK}?\s?(?P<area>[0-9]{{3}})[-\s－ー‐−]?(?P<rest>[0-9]{{4}})")
LABEL = rf"(?:{MARK}|郵便番号[:：]?)\s?"
FOUND = re.compile(rf"{LABEL}(?P<code>[0-9]{{3}}[-－]?[0-9]{{4}})(?![0-9])")


@dataclass(frozen=True)
class PostalCode:
    value: str
    start: int
    end: int


def validate(text: str) -> Validation:
    """A leading 〒 and one hyphen or space after the third digit are ignored; given as NNN-NNNN."""
    text = value_text(MODULE, "text", text)
    plain = ascii_digits(text).strip()
    found = CODE.fullmatch(plain)
    if found is None:
        return Validation(False, plain, f"a postal code has {DIGITS} digits, as NNN-NNNN")
    return Validation(True, f"{found['area']}-{found['rest']}")


def detect(text: str) -> tuple[PostalCode, ...]:
    """Codes after 〒 or 郵便番号 only, since a bare NNN-NNNN is as often a telephone number."""
    text = running_text(MODULE, "text", text)
    view = ascii_digits(text)
    return tuple(
        PostalCode(validate(match["code"]).value, match.start("code"), match.end("code"))
        for match in FOUND.finditer(view)
    )


__all__ = ["PostalCode", "detect", "validate"]
