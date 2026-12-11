"""ZIP Codes by format: five digits, or nine with the ZIP+4 add-on; a valid one may be unused."""

import re

from motif.agent.contracts import Validation
from motif.packs.us._shared.digits import ascii_digits
from motif.packs.us._shared.limits import value_text

MODULE = "packs/us/postal.py"
CODE = re.compile(r"([0-9]{5})(?:[-－\s]?([0-9]{4}))?")


def validate(value: str) -> Validation:
    """The value is 12345 or 12345-6789."""
    value = ascii_digits(value_text(MODULE, "value", value)).strip()
    found = CODE.fullmatch(value)
    if found is None:
        return Validation(False, value, "a ZIP Code has 5 digits, or 9 with the ZIP+4 add-on")
    return Validation(True, "-".join(part for part in found.groups() if part))


__all__ = ["validate"]
