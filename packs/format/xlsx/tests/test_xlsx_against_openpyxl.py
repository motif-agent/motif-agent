"""Workbooks openpyxl writes read back the same through this pack and through openpyxl."""

import io
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.xlsx import sheet

openpyxl = pytest.importorskip("openpyxl")

CORPUS = settings(max_examples=300, derandomize=True, database=None, deadline=None)
ERRORS = ("#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!")
TEXT = st.text(
    st.characters(codec="utf-8", exclude_categories=("Cc", "Cs", "Co", "Cn")), min_size=1
).filter(lambda value: not value.startswith(("=", "#")))
VALUES = st.one_of(
    TEXT,
    st.integers(min_value=-(10**15), max_value=10**15),
    st.floats(allow_nan=False, allow_infinity=False, width=64),
    st.booleans(),
    st.dates(min_value=date(1900, 3, 1), max_value=date(9999, 12, 31)),
    st.datetimes(min_value=datetime(1900, 3, 1), max_value=datetime(9999, 12, 31)).map(
        lambda moment: moment.replace(microsecond=0)
    ),
    st.times().map(lambda moment: moment.replace(microsecond=0)),
    st.sampled_from(ERRORS),
)
GRID = st.lists(st.lists(st.none() | VALUES, min_size=1, max_size=5), min_size=1, max_size=6)


def written(grid: list[list[Any]]) -> bytes:
    book = openpyxl.Workbook()
    book.active.title = "Data"
    for row in grid:
        book.active.append(row)
    book.create_sheet("Other")["A1"] = "other"
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def expected(value: Any, number_format: str) -> Any:
    """What this pack reports for a value openpyxl read back."""
    if isinstance(value, str) and value in ERRORS:
        return sheet.CellError(value)
    if isinstance(value, bool | time):
        return value
    if isinstance(value, datetime):
        return value.date() if "h" not in number_format else value
    if isinstance(value, int | float):
        return float(value)
    return value


def cells_by_openpyxl(data: bytes) -> dict[tuple[str, str], Any]:
    book = openpyxl.load_workbook(io.BytesIO(data))
    return {
        (found.title, cell.coordinate): expected(cell.value, cell.number_format)
        for found in book.worksheets
        for row in found.iter_rows()
        for cell in row
        if cell.value is not None
    }


def cells_by_pack(data: bytes) -> dict[tuple[str, str], Any]:
    """Numbers as floats: openpyxl writes at most 17 digits and reads them back as floats."""
    return {
        (found.name, cell.reference): float(cell.value)
        if isinstance(cell.value, Decimal)
        else cell.value
        for found in sheet.extract(data)
        for cell in found.cells
    }


@CORPUS
@given(GRID)
def test_every_cell_openpyxl_writes_reads_back_as_openpyxl_reads_it(grid: list[list[Any]]) -> None:
    data = written(grid)
    assert cells_by_pack(data) == cells_by_openpyxl(data)


def test_formulas_merged_ranges_and_hidden_sheets_match_openpyxl() -> None:
    book = openpyxl.Workbook()
    book.active.title = "Data"
    book.active.append([1, 2, "=A1+B1", "=SUM(A1:B1)*2"])
    book.active.merge_cells("A3:C4")
    book.active["A3"] = "merged"
    hidden = book.create_sheet("Hidden")
    hidden["B2"] = "kept"
    hidden.sheet_state = "hidden"
    buffer = io.BytesIO()
    book.save(buffer)
    found = {item.name: item for item in sheet.extract(buffer.getvalue(), formulas=True)}
    reference = openpyxl.load_workbook(io.BytesIO(buffer.getvalue()))
    formulas = {
        cell.reference: cell.formula for cell in found["Data"].cells if cell.formula is not None
    }
    assert formulas == {
        cell.coordinate: cell.value.removeprefix("=")
        for cell in reference["Data"][1]
        if isinstance(cell.value, str) and cell.value.startswith("=")
    }
    assert found["Data"].merged == tuple(str(r) for r in reference["Data"].merged_cells.ranges)
    assert [found[name].visible for name in ("Data", "Hidden")] == [
        reference[name].sheet_state == "visible" for name in ("Data", "Hidden")
    ]
