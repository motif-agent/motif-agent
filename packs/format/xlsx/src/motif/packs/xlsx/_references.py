import re
from dataclasses import dataclass

MODULE = "packs/xlsx/_references.py"
MAX_ROWS = 1_048_576
MAX_COLUMNS = 16_384
ALPHABET = 26
REFERENCE = re.compile(r"([A-Za-z]{1,3})([0-9]{1,7})")


@dataclass(frozen=True)
class Area:
    top: int
    left: int
    bottom: int
    right: int

    def __str__(self) -> str:
        return f"{name(self.top, self.left)}:{name(self.bottom, self.right)}"


def letters(column: int) -> str:
    text = ""
    while column:
        column, rest = divmod(column - 1, ALPHABET)
        text = chr(ord("A") + rest) + text
    return text


def name(row: int, column: int) -> str:
    """The A1 name of a cell, from its 1-based row and column."""
    return f"{letters(column)}{row}"


def column(text: str) -> int:
    """The 1-based column a run of letters names, such as 28 for ``AB``."""
    found = 0
    for letter in text.upper():
        found = found * ALPHABET + ord(letter) - ord("A") + 1
    return found


def position(reference: str, where: str) -> tuple[int, int]:
    """The 1-based (row, column) of an A1 reference inside Excel's grid."""
    match = REFERENCE.fullmatch(reference)
    across = column(match[1]) if match else 0
    row = int(match[2]) if match else 0
    if not 1 <= row <= MAX_ROWS or not 1 <= across <= MAX_COLUMNS:
        raise ValueError(f"{MODULE}: {where}: {reference!r} is not a cell reference")
    return row, across


def area(text: str, where: str) -> Area:
    """A range such as ``B2:C3``; one cell stands for a range of one, and corners may be swapped."""
    first, _, second = text.partition(":")
    top, left = position(first, where)
    bottom, right = position(second, where) if second else (top, left)
    return Area(min(top, bottom), min(left, right), max(top, bottom), max(left, right))
