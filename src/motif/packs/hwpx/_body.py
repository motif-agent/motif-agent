"""Walk OWPML section XML: paragraphs (``p > run > t``) and tables (``tbl > tr > tc``).

Only the body flow is read: paragraphs, and tables placed in them, nested tables included.
Text boxes, footnotes, endnotes, headers, footers, pictures and equations are skipped.
"""

import re
from collections.abc import Iterator
from xml.etree.ElementTree import Element

from motif.packs.hwpx._archive import local

MODULE = "packs/hwpx/_body.py"
MAX_DEPTH = 32
MAX_CELLS = 100_000
DIGITS = re.compile(r"[0-9]{1,9}")
# Inline elements of hp:t that stand for a character.
INLINE = {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " ", "hyphen": "-"}
type Grid = tuple[tuple[str, ...], ...]


def _children(element: Element, name: str) -> Iterator[Element]:
    return (child for child in element if local(child.tag) == name)


def _run_text(t: Element) -> str:
    parts = [t.text or ""]
    for child in t:
        parts.append(INLINE.get(local(child.tag), ""))
        parts.append(child.tail or "")
    return "".join(parts)


def _items(paragraph: Element) -> Iterator[Element]:
    for child in paragraph:
        if local(child.tag) == "run":
            yield from child
        else:
            yield child


def paragraph_lines(paragraph: Element, depth: int = 0) -> list[str]:
    """Lines of one paragraph; each table in it becomes tab-separated rows of its own."""
    lines: list[str] = []
    buffer: list[str] = []
    pending = True
    for item in _items(paragraph):
        name = local(item.tag)
        if name == "t":
            buffer.append(_run_text(item))
            pending = True
        elif name == "tbl":
            if buffer:
                lines.append("".join(buffer))
            buffer, pending = [], False
            lines.extend(table_lines(item, depth + 1))
    if pending:
        lines.append("".join(buffer))
    return lines


def section_lines(section: Element) -> list[str]:
    """Lines of a section's top-level paragraphs, in order."""
    return [line for p in _children(section, "p") for line in paragraph_lines(p)]


def cell_text(cell: Element, depth: int) -> str:
    """A cell's paragraphs joined by newlines."""
    lines = [
        line
        for sublist in _children(cell, "subList")
        for p in _children(sublist, "p")
        for line in paragraph_lines(p, depth)
    ]
    return "\n".join(lines)


def table_lines(table: Element, depth: int) -> list[str]:
    """One line per row: each cell present in the XML, tabs between them, once per merge."""
    if depth > MAX_DEPTH:
        raise ValueError(f"{MODULE}: tbl: tables nested more than {MAX_DEPTH} deep")
    return [
        "\t".join(
            " ".join(cell_text(cell, depth).replace("\t", " ").split("\n"))
            for cell in _children(row, "tc")
        )
        for row in _children(table, "tr")
    ]


def _number(element: Element | None, name: str) -> int | None:
    value = None if element is None else element.get(name)
    if value is None or not DIGITS.fullmatch(value.strip()):
        return None
    return int(value)


def table_grid(table: Element) -> Grid:
    """A table as a rectangular grid of cell strings.

    A merged cell's text is put at its top-left position; the positions it covers through
    ``rowSpan``/``colSpan`` (from ``hp:cellSpan`` or the ``hp:tc`` itself) are empty strings.
    Positions come from ``hp:cellAddr`` when given, otherwise from the next free column of
    the row. Rows shorter than the widest row are padded with empty strings.
    """
    placed: dict[tuple[int, int], str] = {}
    covered: set[tuple[int, int]] = set()
    height = width = work = 0
    for row_index, row in enumerate(_children(table, "tr")):
        column = 0
        for cell in _children(row, "tc"):
            span = next(_children(cell, "cellSpan"), None)
            address = next(_children(cell, "cellAddr"), None)
            rows = max(1, _number(span, "rowSpan") or _number(cell, "rowSpan") or 1)
            columns = max(1, _number(span, "colSpan") or _number(cell, "colSpan") or 1)
            top = _number(address, "rowAddr")
            left = _number(address, "colAddr")
            if top is None or left is None:
                top = row_index
                while (top, column) in covered:
                    column += 1
                left = column
            height, width = max(height, top + rows), max(width, left + columns)
            work += rows * columns
            if height * width > MAX_CELLS or work > MAX_CELLS:
                raise ValueError(f"{MODULE}: tbl: more than {MAX_CELLS} cells")
            covered.update((top + r, left + c) for r in range(rows) for c in range(columns))
            placed[top, left] = cell_text(cell, 1)
            column = left + columns
    return tuple(tuple(placed.get((r, c), "") for c in range(width)) for r in range(height))


def tables(section: Element) -> Iterator[Element]:
    """Every table of a section in document order, a table before those nested in it."""
    return (element for element in section.iter() if local(element.tag) == "tbl")
