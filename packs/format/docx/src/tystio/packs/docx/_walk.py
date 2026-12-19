"""The body in reading order: paragraphs and tables, split into sections."""

from collections.abc import Iterator
from dataclasses import dataclass
from types import MappingProxyType
from xml.etree.ElementTree import Element

from tystio.packs._shared.archive import local
from tystio.packs.docx._document import (
    Document,
    child,
    heading,
    list_level,
    number,
    numbering,
    outline,
    resolved,
    value,
)

MODULE = "packs/docx/_walk.py"
MAX_DEPTH = 32
MAX_CELLS = 100_000
MAX_TOTAL_CELLS = 1_000_000
WRAPPERS = frozenset({"sdt", "sdtContent", "customXml"})
INLINE_WRAPPERS = WRAPPERS | {
    "r",
    "hyperlink",
    "ins",
    "smartTag",
    "fldSimple",
    "moveTo",
    "bdo",
    "dir",
    "ruby",
    "rubyBase",
}
INLINE = MappingProxyType({"tab": "\t", "ptab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"})
type Table = tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class ListItem:
    """``level`` counts from 1; ``ordered`` is false for bullets and unnumbered levels."""

    level: int
    ordered: bool


@dataclass(frozen=True)
class Paragraph:
    """``style`` is the paragraph style's name; ``heading`` its outline level from 1 to 9."""

    text: str
    style: str | None
    heading: int | None
    item: ListItem | None


type Block = Paragraph | Table


def unwrapped(element: Element, names: frozenset[str]) -> Iterator[Element]:
    """The children of ``element``, with the children of content controls in their place."""
    stack = [iter(element)]
    while stack:
        item = next(stack[-1], None)
        if item is None:
            stack.pop()
        elif local(item.tag) in names:
            stack.append(iter(item))
        else:
            yield item


def paragraph_text(paragraph: Element) -> str:
    """Runs, links, insertions and ruby bases; deletions, ruby guides, fields, notes are skipped."""
    parts: list[str] = []
    for item in unwrapped(paragraph, INLINE_WRAPPERS):
        name = local(item.tag)
        parts.append(item.text or "" if name == "t" else INLINE.get(name, ""))
    return "".join(parts)


def _item(document: Document, found: tuple[str, int] | None) -> ListItem | None:
    if found is None:
        return None
    ordered = document.ordered.get(found)
    return None if ordered is None else ListItem(found[1] + 1, ordered)


def paragraph(document: Document, element: Element) -> Paragraph:
    properties = child(element, "pPr")
    identifier = value(child(properties, "pStyle"))
    chain = resolved(document, identifier)
    listed = numbering(properties)
    if listed is None:
        inherited = next((style.numbering for style in chain if style.numbering), None)
        own_level = list_level(properties)
        listed = inherited if inherited is None or own_level is None else (inherited[0], own_level)
    level = outline(properties)
    return Paragraph(
        paragraph_text(element),
        (chain[0].name if chain else identifier),
        heading(chain) if level is None else level or None,
        _item(document, listed),
    )


class _Count:
    def __init__(self) -> None:
        self.cells = 0

    def spend(self, cells: int) -> int:
        self.cells += cells
        if self.cells > MAX_CELLS:
            raise ValueError(f"{MODULE}: tbl: more than {MAX_CELLS} cells")
        return cells


class Walk:
    """A pass over one document; its tables share one budget of cells."""

    def __init__(self, document: Document) -> None:
        self.document = document
        self.cells = 0

    def spend(self, cells: int) -> None:
        self.cells += cells
        if self.cells > MAX_TOTAL_CELLS:
            raise ValueError(f"{MODULE}: data: tables with more than {MAX_TOTAL_CELLS} cells")

    def cell_text(self, cell: Element, depth: int) -> str:
        found: list[str] = []
        for item in unwrapped(cell, WRAPPERS):
            name = local(item.tag)
            if name == "p":
                found.append(paragraph_text(item))
            elif name == "tbl":
                found.extend("\t".join(row) for row in self.grid(item, depth=depth + 1))
        return "\n".join(found)

    def _row(self, row: Element, depth: int, used: _Count) -> list[str]:
        cells = [""] * used.spend(number(child(child(row, "trPr"), "gridBefore")) or 0)
        for cell in unwrapped(row, WRAPPERS):
            if local(cell.tag) == "tc":
                properties = child(cell, "tcPr")
                columns = used.spend(max(number(child(properties, "gridSpan")) or 1, 1))
                merge = child(properties, "vMerge")
                covered = merge is not None and value(merge) != "restart"
                cells.append("" if covered else self.cell_text(cell, depth))
                cells.extend([""] * (columns - 1))
        return cells

    def grid(self, table: Element, *, depth: int = 1) -> Table:
        """Rows of cell text; a merged cell's text is in its first cell, covered cells are empty."""
        if depth > MAX_DEPTH:
            raise ValueError(f"{MODULE}: tbl: tables nested more than {MAX_DEPTH} deep")
        used = _Count()
        rows = [
            self._row(row, depth, used)
            for row in unwrapped(table, WRAPPERS)
            if local(row.tag) == "tr"
        ]
        width = max((len(cells) for cells in rows), default=0)
        if len(rows) * width > MAX_CELLS:
            raise ValueError(f"{MODULE}: tbl: more than {MAX_CELLS} cells")
        self.spend(len(rows) * width)
        return tuple(tuple(cells + [""] * (width - len(cells))) for cells in rows)

    def sections(self) -> list[list[Block]]:
        """Body paragraphs and tables, a new section after each paragraph that ends one."""
        found: list[list[Block]] = [[]]
        for element in unwrapped(self.document.body, WRAPPERS):
            name = local(element.tag)
            if name == "p":
                found[-1].append(paragraph(self.document, element))
                if child(child(element, "pPr"), "sectPr") is not None:
                    found.append([])
            elif name == "tbl":
                found[-1].append(self.grid(element))
        if len(found) > 1 and not found[-1]:
            found.pop()
        return found


def lines(block: Block) -> list[str]:
    if isinstance(block, Paragraph):
        return [block.text]
    return [
        "\t".join(" ".join(cell.replace("\t", " ").split("\n")) for cell in row) for row in block
    ]
