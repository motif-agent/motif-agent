"""OpenDART corporation codes: eight digits, checked for format only."""

import re

MODULE = "packs/dart/corporation.py"
CODE = re.compile(r"[0-9]{8}")


def validate(code: str) -> str:
    """Check the eight-digit format only; a code that passes may not belong to a company."""
    if not isinstance(code, str) or not CODE.fullmatch(code):
        raise ValueError(f"{MODULE}: corp_code: {code!r} must be eight digits")
    return code


__all__ = ["validate"]
