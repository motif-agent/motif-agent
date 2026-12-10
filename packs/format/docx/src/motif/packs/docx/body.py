"""The body of a DOCX document in reading order: paragraphs with their style, and tables."""

from motif.packs.docx import _document, _walk
from motif.packs.docx._shared.archive import Archive
from motif.packs.docx._walk import Block, ListItem, Paragraph

MODULE = "packs/docx/body.py"


def read(data: bytes) -> list[list[Block]]:
    with Archive(_document.MODULE, data) as archive:
        return _walk.Walk(_document.read(archive)).sections()


def extract(data: bytes) -> tuple[Block, ...]:
    """Body paragraphs and tables; headers, footers, notes, comments and text boxes are not read."""
    return tuple(block for section in read(data) for block in section)


__all__ = ["Block", "ListItem", "Paragraph", "extract"]
