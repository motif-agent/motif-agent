"""The tables of a PPTX presentation as rows of cell text, slide by slide."""

from tystio.packs.pptx import slide
from tystio.packs.pptx.slide import Table

MODULE = "packs/pptx/table.py"
MAX_TABLES = 10_000


def extract(data: bytes) -> tuple[Table, ...]:
    """Tables in show order; a merged cell's text is in its first cell, covered cells are empty."""
    grids = tuple(
        content
        for found in slide.extract(data)
        for content in found.content
        if isinstance(content, tuple)
    )
    if len(grids) > MAX_TABLES:
        raise ValueError(f"{MODULE}: data: more than {MAX_TABLES} tables")
    return grids


__all__ = ["Table", "extract"]
