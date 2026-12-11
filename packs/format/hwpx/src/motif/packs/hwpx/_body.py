import re
from collections.abc import Iterator
from types import MappingProxyType
from xml.etree.ElementTree import Element

from motif.packs.hwpx._shared.archive import local

MODULE = "packs/hwpx/_body.py"
MAX_DEPTH = 32
MAX_CELLS = 100_000
MAX_TOTAL_CELLS = 1_000_000
DIGITS = re.compile(r"[0-9]{1,9}")
INLINE = MappingProxyType(
    {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " ", "hyphen": "-"}
)
# Why: OWPML marks a tracked change with empty begin and end elements inside hp:t, paired by Id;
# insertBegin and insertEnd need no entry, since inserted text is read as it stands
DELETIONS = MappingProxyType({"deleteBegin": True, "deleteEnd": False})
type Table = tuple[tuple[str, ...], ...]


class Budget:
    """Cells of every table one call lays out, covered cells included, against one bound."""

    def __init__(self, module: str) -> None:
        self.module = module
        self.cells = 0

    def spend(self, cells: int) -> None:
        self.cells += cells
        if self.cells > MAX_TOTAL_CELLS:
            raise ValueError(f"{self.module}: data: tables with more than {MAX_TOTAL_CELLS} cells")


class _Deletions:
    def __init__(self) -> None:
        self.open: set[str] = set()

    def mark(self, element: Element) -> None:
        begins = DELETIONS.get(local(element.tag))
        if begins is None:
            return
        key = element.get("Id", "")
        if begins:
            self.open.add(key)
        elif key:
            self.open.discard(key)
        else:
            self.open.clear()


def _children(element: Element, name: str) -> Iterator[Element]:
    return (child for child in element if local(child.tag) == name)


def accepted(section: Element) -> Element:
    """The section with tracked deletions dropped and each hp:t's marks made characters."""
    deletions = _Deletions()
    inside: set[int] = set()
    for element in list(section.iter()):
        if id(element) in inside:
            continue
        if local(element.tag) != "t":
            deletions.mark(element)
            continue
        parts = [] if deletions.open else [element.text or ""]
        for child in list(element):
            inside.add(id(child))
            deletions.mark(child)
            if not deletions.open:
                parts += [INLINE.get(local(child.tag), ""), child.tail or ""]
            element.remove(child)
        element.text = "".join(parts)
    return section


def _items(paragraph: Element) -> Iterator[Element]:
    for child in paragraph:
        if local(child.tag) == "run":
            yield from child
        else:
            yield child


def paragraph_lines(paragraph: Element, budget: Budget, *, depth: int = 0) -> list[str]:
    lines: list[str] = []
    buffer: list[str] = []
    pending = True
    for item in _items(paragraph):
        name = local(item.tag)
        if name == "t":
            buffer.append(item.text or "")
            pending = True
        elif name == "tbl":
            if buffer:
                lines.append("".join(buffer))
            buffer, pending = [], False
            lines.extend(table_lines(item, budget, depth + 1))
    if pending:
        lines.append("".join(buffer))
    return lines


def section_lines(section: Element, budget: Budget) -> list[str]:
    return [line for p in _children(section, "p") for line in paragraph_lines(p, budget)]


def cell_text(cell: Element, budget: Budget, depth: int) -> str:
    lines = [
        line
        for sublist in _children(cell, "subList")
        for p in _children(sublist, "p")
        for line in paragraph_lines(p, budget, depth=depth)
    ]
    return "\n".join(lines)


def table_lines(table: Element, budget: Budget, depth: int) -> list[str]:
    """Rows of the laid-out grid, so a cell covered by a span leaves an empty column."""
    return [
        "\t".join(" ".join(cell.replace("\t", " ").split("\n")) for cell in row)
        for row in table_grid(table, budget, depth=depth)
    ]


def _number(element: Element | None, name: str) -> int | None:
    value = None if element is None else element.get(name)
    if value is None or not DIGITS.fullmatch(value.strip()):
        return None
    return int(value)


def _extent(cell: Element) -> tuple[int, int]:
    span = next(_children(cell, "cellSpan"), None)
    rows = _number(span, "rowSpan") or _number(cell, "rowSpan") or 1
    columns = _number(span, "colSpan") or _number(cell, "colSpan") or 1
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


def table_grid(table: Element, budget: Budget, *, depth: int = 1) -> Table:
    """Rows of cell text; a merged cell's text is at its top-left, covered cells are empty."""
    if depth > MAX_DEPTH:
        raise ValueError(f"{MODULE}: tbl: tables nested more than {MAX_DEPTH} deep")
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
            placed[top, left] = cell_text(cell, budget, depth)
            column = left + columns
    budget.spend(height * width)
    return tuple(tuple(placed.get((r, c), "") for c in range(width)) for r in range(height))


def tables(section: Element) -> Iterator[Element]:
    """The tables ``section_lines`` reads: in body paragraphs, not headers, notes or text boxes."""
    return (item for p in _children(section, "p") for item in _items(p) if local(item.tag) == "tbl")
