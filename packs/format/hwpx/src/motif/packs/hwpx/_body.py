import re
from collections.abc import Iterator
from types import MappingProxyType
from xml.etree.ElementTree import Element

from motif.packs.hwpx._archive import local

MODULE = "packs/hwpx/_body.py"
MAX_DEPTH = 32
MAX_CELLS = 100_000
DIGITS = re.compile(r"[0-9]{1,9}")
INLINE = MappingProxyType(
    {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " ", "hyphen": "-"}
)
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


def paragraph_lines(paragraph: Element, *, depth: int = 0) -> list[str]:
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
    return [line for p in _children(section, "p") for line in paragraph_lines(p)]


def cell_text(cell: Element, depth: int) -> str:
    lines = [
        line
        for sublist in _children(cell, "subList")
        for p in _children(sublist, "p")
        for line in paragraph_lines(p, depth=depth)
    ]
    return "\n".join(lines)


def table_lines(table: Element, depth: int) -> list[str]:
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


def _extent(cell: Element) -> tuple[int, int]:
    span = next(_children(cell, "cellSpan"), None)
    rows = max(1, _number(span, "rowSpan") or _number(cell, "rowSpan") or 1)
    columns = max(1, _number(span, "colSpan") or _number(cell, "colSpan") or 1)
    return rows, columns


def _origin(
    cell: Element, row_index: int, column: int, covered: set[tuple[int, int]]
) -> tuple[int, int]:
    address = next(_children(cell, "cellAddr"), None)
    top, left = _number(address, "rowAddr"), _number(address, "colAddr")
    if top is not None and left is not None:
        return top, left
    while (row_index, column) in covered:
        column += 1
    return row_index, column


def table_grid(table: Element) -> Grid:
    placed: dict[tuple[int, int], str] = {}
    covered: set[tuple[int, int]] = set()
    height = width = work = 0
    for row_index, row in enumerate(_children(table, "tr")):
        column = 0
        for cell in _children(row, "tc"):
            rows, columns = _extent(cell)
            top, left = _origin(cell, row_index, column, covered)
            height, width = max(height, top + rows), max(width, left + columns)
            work += rows * columns
            if height * width > MAX_CELLS or work > MAX_CELLS:
                raise ValueError(f"{MODULE}: tbl: more than {MAX_CELLS} cells")
            covered.update((top + r, left + c) for r in range(rows) for c in range(columns))
            placed[top, left] = cell_text(cell, 1)
            column = left + columns
    return tuple(tuple(placed.get((r, c), "") for c in range(width)) for r in range(height))


def tables(section: Element) -> Iterator[Element]:
    pending = list(reversed(section))
    while pending:
        element = pending.pop()
        if local(element.tag) == "tbl":
            yield element
        else:
            pending.extend(reversed(element))
