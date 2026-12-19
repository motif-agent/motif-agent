from datetime import date, datetime, time
from decimal import Decimal

import pytest

from tystio.packs.xlsx import _dates, sheet
from tystio.packs.xlsx._dates import Kind
from xlsx_support import cell, row, styles, workbook, worksheet


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("yyyy-mm-dd", Kind.DATE),
        ("d\\-mmm", Kind.DATE),
        ("mmm yy", Kind.DATE),
        ("h:mm", Kind.TIME),
        ("mm:ss", Kind.TIME),
        ("h:mm AM/PM", Kind.TIME),
        ("h:mm a/p", Kind.TIME),
        ("yyyy-mm-dd hh:mm:ss", Kind.DATETIME),
        ("m/d/yy h:mm", Kind.DATETIME),
        ("[$-409]dddd, mmmm d", Kind.DATE),
        ("[Red]yyyy", Kind.DATE),
        ("[h]:mm:ss", Kind.NUMBER),
        ("[mm]:ss", Kind.NUMBER),
        ("[SS]", Kind.NUMBER),
        ("0.00", Kind.NUMBER),
        ("General", Kind.NUMBER),
        ('0 "days"', Kind.NUMBER),
        ('0 "unclosed', Kind.NUMBER),
        ("0_m", Kind.NUMBER),
        ("*d0", Kind.NUMBER),
        ("[Red", Kind.NUMBER),
        ("0;yyyy", Kind.NUMBER),
        ("", Kind.NUMBER),
    ],
)
def test_format_codes_show_dates_times_or_numbers(code: str, expected: Kind) -> None:
    assert _dates.kind(code) is expected


def dated(value: str, number_format: int, *, date1904: bool = False) -> object:
    properties = '<workbookPr date1904="1"/>' if date1904 else '<workbookPr date1904="false"/>'
    data = workbook(
        worksheet(row(1, cell("A1", value, style=1))),
        style=styles(0, number_format, codes={164: "yyyy-mm-dd", 165: "h:mm", 166: "[h]:mm"}),
        properties=properties,
    )
    (found,) = sheet.extract(data)
    return found.cells[0].value


@pytest.mark.parametrize(
    ("value", "number_format", "expected"),
    [
        ("45352", 14, date(2024, 3, 1)),
        ("45352", 164, date(2024, 3, 1)),
        ("45352.5", 14, datetime(2024, 3, 1, 12)),
        ("45352.5", 22, datetime(2024, 3, 1, 12)),
        ("45352", 22, datetime(2024, 3, 1)),
        ("0.5416666666666666", 18, time(13)),
        ("0.5416666666666666", 165, time(13)),
        ("0", 20, time(0)),
        ("1.25", 20, datetime(1900, 1, 1, 6)),
        ("1", 14, date(1900, 1, 1)),
        ("59", 14, date(1900, 2, 28)),
        ("61", 14, date(1900, 3, 1)),
        ("60", 14, Decimal(60)),
        ("0", 14, Decimal(0)),
        ("0.5", 22, Decimal("0.5")),
        ("-1", 14, Decimal(-1)),
        ("2958465", 14, date(9999, 12, 31)),
        ("2958465.999999999999", 22, Decimal("2958465.999999999999")),
        ("1E+20", 14, Decimal("1E+20")),
        ("1.5", 46, Decimal("1.5")),
        ("1.5", 166, Decimal("1.5")),
        ("1.5", 30, Decimal("1.5")),
        ("45352", 2, Decimal(45352)),
    ],
)
def test_serials_with_a_date_format_become_dates(
    value: str, number_format: int, expected: object
) -> None:
    assert dated(value, number_format) == expected


@pytest.mark.parametrize(
    ("value", "number_format", "expected"),
    [
        ("45292.52083333334", 22, datetime(2024, 1, 1, 12, 30)),
        ("44927.99999999999", 22, datetime(2023, 1, 2)),
        ("0.5208333333333334", 21, time(12, 30)),
        ("45292.5208333", 22, datetime(2024, 1, 1, 12, 29, 59, 997000)),
        ("45292.0000000058", 22, datetime(2024, 1, 1, 0, 0, 0, 1000)),
        ("45292.0000000057", 14, date(2024, 1, 1)),
    ],
)
def test_serials_are_rounded_to_the_millisecond_like_excel(
    value: str, number_format: int, expected: object
) -> None:
    assert dated(value, number_format) == expected


def test_the_1904_date_system_counts_from_1904() -> None:
    assert dated("0", 14, date1904=True) == date(1904, 1, 1)
    assert dated("43890", 14, date1904=True) == date(2024, 3, 1)
    assert dated("2957003", 14, date1904=True) == date(9999, 12, 31)
    assert dated("2957004", 14, date1904=True) == Decimal(2957004)


def test_cells_without_a_known_style_stay_numbers() -> None:
    data = workbook(
        worksheet(row(1, cell("A1", "45352", style=9), cell("B1", "45352", style="x"))),
        style=styles(14),
    )
    (found,) = sheet.extract(data)
    assert [item.value for item in found.cells] == [Decimal(45352), Decimal(45352)]
    unstyled = workbook(worksheet(row(1, cell("A1", "45352", style=0))))
    assert sheet.extract(unstyled)[0].cells[0].value == Decimal(45352)
    odd = styles(14).replace('numFmtId="14" fontId', 'numFmtId="x" fontId')
    assert sheet.extract(workbook(worksheet(row(1, cell("A1", "1"))), style=odd))[0].cells[
        0
    ].value == Decimal(1)
