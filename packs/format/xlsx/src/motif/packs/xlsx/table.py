"""Each sheet of an XLSX workbook as rows of values, a merged range's value at its top-left."""

from dataclasses import dataclass

from motif.packs.xlsx import _references, _workbook, sheet
from motif.packs.xlsx._shared.archive import Archive
from motif.packs.xlsx.sheet import Sheet, Value

MODULE = "packs/xlsx/table.py"
MAX_TOTAL_CELLS = 1_000_000

type Row = tuple[Value | None, ...]


@dataclass(frozen=True)
class Table:
    """``origin`` names the cell at the top-left of ``rows``: the first used row and column."""

    sheet: str
    origin: str
    rows: tuple[Row, ...]


class Budget:
    def __init__(self) -> None:
        self.cells = 0

    def spend(self, cells: int) -> None:
        self.cells += cells
        if self.cells > MAX_TOTAL_CELLS:
            raise ValueError(f"{MODULE}: data: tables with more than {MAX_TOTAL_CELLS} cells")


def grid(found: Sheet, budget: Budget) -> Table:
    used = [cell for cell in found.cells if cell.value is not None]
    if not used:
        return Table(found.name, "A1", ())
    top, left = min(cell.row for cell in used), min(cell.column for cell in used)
    bottom, right = max(cell.row for cell in used), max(cell.column for cell in used)
    budget.spend((bottom - top + 1) * (right - left + 1))
    rows: list[list[Value | None]] = [[None] * (right - left + 1) for _ in range(top, bottom + 1)]
    for cell in used:
        rows[cell.row - top][cell.column - left] = cell.value
    for merged in found.merged:
        area = _references.area(merged, found.name)
        rows_in = range(max(area.top, top), min(area.bottom, bottom) + 1)
        columns_in = range(max(area.left, left), min(area.right, right) + 1)
        budget.spend(len(rows_in) * len(columns_in))
        for row in rows_in:
            for column in columns_in:
                if (row, column) != (area.top, area.left):
                    rows[row - top][column - left] = None
    return Table(found.name, _references.name(top, left), tuple(tuple(row) for row in rows))


def extract(data: bytes, *, name: str | None = None) -> tuple[Table, ...]:
    """One table per sheet, or only ``name``; cells a merged range covers are ``None``."""
    budget = Budget()
    with Archive(_workbook.MODULE, data) as archive:
        found = sheet.read(archive, _workbook.read(archive, name), formulas=False)
    return tuple(grid(item, budget) for item in found)


__all__ = ["Row", "Table", "extract"]
