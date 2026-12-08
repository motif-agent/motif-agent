"""Tables of an HWPX document as rows of cell strings: ``table.extract(data)``.

Every ``hp:tbl`` is returned in document order, a table before the tables nested in its
cells. Each table is a rectangular grid: a merged cell (``rowSpan``/``colSpan``) holds its
text at its top-left position and the positions it covers are empty strings. A cell with
several paragraphs joins them with newlines; a nested table in a cell is written as
tab-separated rows.
"""

from motif.packs.hwpx import _archive, _body

MODULE = "packs/hwpx/table.py"
type Table = tuple[tuple[str, ...], ...]


def extract(data: bytes) -> tuple[Table, ...]:
    """The tables of an HWPX document, each a tuple of rows of cell strings."""
    return tuple(
        _body.table_grid(table)
        for section in _archive.sections(data)
        for table in _body.tables(section)
    )


__all__ = ["Table", "extract"]
