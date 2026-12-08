"""OpenDART corporation codes (고유번호): eight digits, not the six-digit stock code.

The code of a company is listed in OpenDART's ``corpCode.xml``. ``validate`` checks the format
only; a code that passes may not belong to any company.
"""

import re

MODULE = "packs/dart/corporation.py"
CODE = re.compile(r"^\d{8}$")


def validate(code: str) -> str:
    """Give ``code`` back if it is eight digits; raise ``ValueError`` otherwise."""
    if not isinstance(code, str) or not CODE.fullmatch(code):
        raise ValueError(f"{MODULE}: corp_code: {code!r} must be eight digits")
    return code


__all__ = ["validate"]
