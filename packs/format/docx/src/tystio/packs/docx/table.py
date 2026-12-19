"""The tables in a DOCX document's body as rows of cell text, with limits on count and size."""

from tystio.packs.docx import body
from tystio.packs.docx._walk import Table

MODULE = "packs/docx/table.py"
MAX_TABLES = 10_000


def extract(data: bytes) -> tuple[Table, ...]:
    """Body tables in order; a table inside a cell is read as lines of that cell's text."""
    grids = tuple(found for found in body.extract(data) if isinstance(found, tuple))
    if len(grids) > MAX_TABLES:
        raise ValueError(f"{MODULE}: data: more than {MAX_TABLES} tables")
    return grids


__all__ = ["Table", "extract"]
