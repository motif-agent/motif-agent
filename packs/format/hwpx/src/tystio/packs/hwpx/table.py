"""The tables in an HWPX document's body as rows of cell text, with limits on count and size."""

from tystio.packs.hwpx import _archive, _body
from tystio.packs.hwpx._body import Table

MODULE = "packs/hwpx/table.py"
MAX_TABLES = 10_000


def extract(data: bytes) -> tuple[Table, ...]:
    """Tables in order; a merged cell's text is at its top-left and covered cells are empty."""
    grids: list[Table] = []
    budget = _body.Budget(MODULE)
    for section in _archive.sections(data):
        for found in _body.tables(section):
            if len(grids) == MAX_TABLES:
                raise ValueError(f"{MODULE}: data: more than {MAX_TABLES} tables")
            grids.append(_body.table_grid(found, budget))
    return tuple(grids)


__all__ = ["Table", "extract"]
