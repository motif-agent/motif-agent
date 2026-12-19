"""BIC (ISO 9362): the format only; a code that passes may not be registered."""

import re

from tystio.agent.contracts import Validation
from tystio.packs.iso20022.identifier._check import compact

MODULE = "packs/iso20022/identifier/bic.py"
SHAPE = re.compile(r"[A-Z0-9]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?")


def validate(value: str) -> Validation:
    """Party prefix, two-letter country, suffix, and an optional three-character branch."""
    bic = compact(MODULE, value)
    if not SHAPE.fullmatch(bic):
        return Validation(
            False, bic, "not 4 letters or digits, a 2-letter country, 2 more and an optional branch"
        )
    return Validation(True, bic)


__all__ = ["validate"]
