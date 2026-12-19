"""Moving an A1-style formula to another cell, as Excel fills a shared formula."""

import re

from tystio.packs.xlsx import _references

UNRESOLVED = "#REF!"
TOKEN = re.compile(
    r'(?P<text>"(?:[^"]|"")*"?|\'(?:[^\']|\'\')*\'?)'
    r"|(?P<bracket>\[)"
    r"|(?P<word>(?:[^\W0-9]|[\\$])[\w.\\$?]*)"
    r"|(?P<number>[0-9][0-9.]*(?:[eE][-+]?[0-9]+)?)"
)
CELL = re.compile(r"(?P<fixed>\$?)(?P<letters>[A-Za-z]{1,3})(?P<pinned>\$?)(?P<digits>[0-9]{1,7})")
COLUMN = re.compile(r"(\$?)([A-Za-z]{1,3})")
ROW = re.compile(r"(\$?)([0-9]{1,7})")
NAMED = frozenset("([!")
RANGE = ":"


class OffGrid(Exception):
    """A reference moved past the first or last row or column."""


def _bracketed(formula: str, start: int) -> int:
    """The end of the bracketed part opening at ``start``, nested brackets included."""
    depth = 0
    for at in range(start, len(formula)):
        depth += {"[": 1, "]": -1}.get(formula[at], 0)
        if not depth:
            return at + 1
    return len(formula)


def _row(absolute: str, digits: str, rows: int) -> str:
    row = int(digits)
    if absolute:
        return f"${row}"
    if not 1 <= row + rows <= _references.MAX_ROWS:
        raise OffGrid(digits)
    return str(row + rows)


def _column(absolute: str, letters: str, columns: int) -> str:
    column = _references.column(letters)
    if absolute:
        return f"${letters.upper()}"
    if not 1 <= column + columns <= _references.MAX_COLUMNS:
        raise OffGrid(letters)
    return _references.letters(column + columns)


def _in_grid(letters: str | None, digits: str | None) -> bool:
    """Whether the parts given lie inside Excel's grid; otherwise the word is a name."""
    column = _references.column(letters) if letters else 1
    row = int(digits) if digits else 1
    return 1 <= row <= _references.MAX_ROWS and 1 <= column <= _references.MAX_COLUMNS


def _word(word: str, rows: int, columns: int, *, ranged: bool) -> str:
    """A cell, or beside ``:`` a whole column or row, moved; any other word as written."""
    if (found := CELL.fullmatch(word)) and _in_grid(found["letters"], found["digits"]):
        column = _column(found["fixed"], found["letters"], columns)
        return column + _row(found["pinned"], found["digits"], rows)
    if ranged and (found := COLUMN.fullmatch(word)) and _in_grid(found[2], None):
        return _column(found[1], found[2], columns)
    if ranged and (found := ROW.fullmatch(word)) and _in_grid(None, found[2]):
        return _row(found[1], found[2], rows)
    return word


def moved(formula: str, rows: int, columns: int) -> str:
    """``formula`` with relative references moved, other sheets' too; ``#REF!`` past the grid."""
    parts: list[str] = []
    at = 0
    try:
        while at < len(formula):
            found = TOKEN.match(formula, at)
            if found is None:
                parts.append(formula[at])
                at += 1
                continue
            end = _bracketed(formula, at) if found["bracket"] else found.end()
            token = formula[at:end]
            after = formula[end : end + 1]
            if (found["word"] or found["number"]) and not (after and after in NAMED):
                ranged = RANGE in (formula[at - 1 : at], after)
                token = _word(token, rows, columns, ranged=ranged)
            parts.append(token)
            at = end
    except OffGrid:
        return UNRESOLVED
    return "".join(parts)
