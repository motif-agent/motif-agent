"""LEI (ISO 17442): 18 letters or digits and two MOD 97-10 check digits."""

import re

from tystio.agent.contracts import Validation
from tystio.packs.iso20022.identifier._check import compact, remainder

MODULE = "packs/iso20022/identifier/lei.py"
SHAPE = re.compile(r"[A-Z0-9]{18}[0-9]{2}")
VALID_REMAINDER = 1


def validate(value: str) -> Validation:
    """Spaces and case are ignored; a code that passes may not have been issued."""
    lei = compact(MODULE, value)
    if not SHAPE.fullmatch(lei):
        return Validation(False, lei, "not 18 letters or digits and two check digits")
    if remainder(lei) != VALID_REMAINDER:
        return Validation(False, lei, "check digits do not match")
    return Validation(True, lei)


__all__ = ["validate"]
