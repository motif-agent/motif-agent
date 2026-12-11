"""The slides of a PPTX presentation: title, text frames and tables in order, and notes."""

from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType
from xml.etree.ElementTree import Element

from motif.packs.pptx import _presentation
from motif.packs.pptx._presentation import child, children
from motif.packs.pptx._shared.archive import Archive, local

MODULE = "packs/pptx/slide.py"
MAX_DEPTH = 32
MAX_CELLS = 100_000
MAX_TOTAL_CELLS = 1_000_000
TITLES = frozenset({"title", "ctrTitle"})
TRUE = frozenset({"1", "true"})
INLINE = MappingProxyType({"br": "\n"})
type Table = tuple[tuple[str, ...], ...]
type Content = str | Table
type Shapes = list[tuple[str | None, Content]]


@dataclass(frozen=True)
class Slide:
    """``content`` holds text frames and tables in drawing order, the title apart from them."""

    number: int
    title: str | None
    content: tuple[Content, ...]
    notes: str | None
    hidden: bool


def _paragraph(paragraph: Element) -> str:
    parts: list[str] = []
    for item in paragraph:
        name = local(item.tag)
        if name in {"r", "fld"}:
            parts.extend(found.text or "" for found in children(item, "t"))
        else:
            parts.append(INLINE.get(name, ""))
    return "".join(parts)


def frame_text(body: Element | None) -> str:
    """The paragraphs of a text body, one line each."""
    return "\n".join(_paragraph(item) for item in children(body, "p"))


def placeholder(shape: Element) -> str | None:
    properties = child(child(shape, "nvSpPr"), "nvPr")
    found = child(properties, "ph")
    return None if found is None else found.get("type", "body")


class _Walk:
    def __init__(self) -> None:
        self.cells = 0

    def grid(self, table: Element) -> Table:
        """Rows of cell text; cells a merged cell covers are empty."""
        rows: list[tuple[str, ...]] = []
        count = 0
        for row in children(table, "tr"):
            cells: list[str] = []
            for cell in children(row, "tc"):
                count += 1
                if count > MAX_CELLS:
                    raise ValueError(f"{MODULE}: tbl: more than {MAX_CELLS} cells")
                covered = {cell.get("hMerge", ""), cell.get("vMerge", "")} & TRUE
                cells.append("" if covered else frame_text(child(cell, "txBody")))
            rows.append(tuple(cells))
        width = max((len(cells) for cells in rows), default=0)
        if len(rows) * width > MAX_CELLS:
            raise ValueError(f"{MODULE}: tbl: more than {MAX_CELLS} cells")
        self.cells += len(rows) * width
        if self.cells > MAX_TOTAL_CELLS:
            raise ValueError(f"{MODULE}: data: tables with more than {MAX_TOTAL_CELLS} cells")
        return tuple(cells + ("",) * (width - len(cells)) for cells in rows)

    def _shape(self, shape: Element) -> Shapes:
        text = frame_text(child(shape, "txBody"))
        return [(placeholder(shape), text)] if text else []

    def _frame(self, shape: Element) -> Shapes:
        data = child(child(shape, "graphic"), "graphicData")
        return [(None, self.grid(table)) for table in children(data, "tbl")]

    def shapes(self, tree: Element, *, depth: int = 1) -> Shapes:
        """Shapes in drawing order with their placeholder type; groups are read through."""
        if depth > MAX_DEPTH:
            raise ValueError(f"{MODULE}: grpSp: groups nested more than {MAX_DEPTH} deep")
        readers: dict[str, Callable[[Element], Shapes]] = {
            "sp": self._shape,
            "graphicFrame": self._frame,
            "grpSp": lambda group: self.shapes(group, depth=depth + 1),
        }
        found: Shapes = []
        for shape in tree:
            reader = readers.get(local(shape.tag))
            if reader is not None:
                found.extend(reader(shape))
        return found


def _tree(root: Element) -> Element | None:
    return child(child(root, "cSld"), "spTree")


def _notes(archive: Archive, part: str | None, walk: _Walk) -> str | None:
    if part is None:
        return None
    tree = _tree(archive.xml(part))
    shapes = [] if tree is None else walk.shapes(tree)
    return "\n".join(
        content for kind, content in shapes if kind == "body" and isinstance(content, str)
    )


def read(archive: Archive, slides: tuple[_presentation.Listed, ...]) -> tuple[Slide, ...]:
    walk = _Walk()
    found: list[Slide] = []
    for number, listed in enumerate(slides, start=1):
        root = archive.xml(listed.part)
        tree = _tree(root)
        shapes = [] if tree is None else walk.shapes(tree)
        first = next((index for index, (kind, _) in enumerate(shapes) if kind in TITLES), None)
        title = None if first is None else shapes[first][1]
        found.append(
            Slide(
                number,
                title if isinstance(title, str) else None,
                tuple(content for index, (_, content) in enumerate(shapes) if index != first),
                _notes(archive, listed.notes, walk),
                root.get("show", "1").lower() not in TRUE,
            )
        )
    return tuple(found)


def extract(data: bytes, *, notes: bool = False) -> tuple[Slide, ...]:
    """Slides in show order; speaker notes are read only when ``notes`` is true."""
    with Archive(_presentation.MODULE, data) as archive:
        return read(archive, _presentation.slides(archive, notes=notes))


__all__ = ["Content", "Slide", "Table", "extract"]
