"""Digits as the packs read them: ASCII, with full-width digits folded to ASCII."""

FULL_WIDTH = str.maketrans("０１２３４５６７８９", "0123456789")


def ascii_digits(text: str) -> str:
    """Full-width digits become ASCII; every other character, and the length, stay the same."""
    return text.translate(FULL_WIDTH)
