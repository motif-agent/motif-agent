"""The tables in an HWPX document's body as rows of cell text, with limits on count and size."""

from motif.packs.hwpx import _archive, _body
from motif.packs.hwpx._body import Table

MODULE = "packs/hwpx/table.py"
MAX_TABLES = 10_000
MAX_TOTAL_CELLS = 1_000_000


def extract(data: bytes) -> tuple[Table, ...]:
    """Tables in order; a merged cell's text is at its top-left and covered cells are empty."""
    grids: list[Table] = []
    area = 0
    for section in _archive.sections(data):
        for found in _body.tables(section):
            if len(grids) == MAX_TABLES:
                raise ValueError(f"{MODULE}: data: more than {MAX_TABLES} tables")
            grid = _body.table_grid(found)
            area += len(grid) * len(grid[0]) if grid else 0
            if area > MAX_TOTAL_CELLS:
                raise ValueError(f"{MODULE}: data: tables with more than {MAX_TOTAL_CELLS} cells")
            grids.append(grid)
    return tuple(grids)


__all__ = ["Table", "extract"]
