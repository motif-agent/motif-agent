"""Chinese postal codes by format: six digits; a valid one may be unused."""

import re

from motif.packs._shared.digits import ascii_digits
from motif.packs._shared.limits import value_text

from motif.agent.contracts import Validation

MODULE = "packs/cn/postal.py"
CODE = re.compile(r"[0-9]{6}")


def validate(value: str) -> Validation:
    value = ascii_digits(value_text(MODULE, "value", value)).strip()
    if CODE.fullmatch(value) is None:
        return Validation(False, value, "a postal code has 6 digits")
    return Validation(True, value)


__all__ = ["validate"]
