from datetime import date, datetime, time
from decimal import Decimal

import pytest

from package_support import STRICT_RELATIONSHIP, content_types, relationships
from tystio.packs import xlsx
from tystio.packs.xlsx import _formulas, _workbook, sheet
from tystio.packs.xlsx.sheet import Cell, CellError, Sheet
from xlsx_support import book, cell, row, strings, workbook, worksheet

STRICT = "http://purl.oclc.org/ooxml/spreadsheetml/main"


def values(data: bytes) -> dict[str, object]:
    (found,) = sheet.extract(data)
    return {item.reference: item.value for item in found.cells}


def test_sheets_come_in_workbook_order() -> None:
    data = workbook(
        worksheet(row(1, cell("A1", "1"))), worksheet(), worksheet(), names=("Data", "b", "a")
    )
    assert [found.name for found in sheet.extract(data)] == ["Data", "b", "a"]


def test_hidden_sheets_are_listed_and_marked() -> None:
    entries = (
        '<sheet name="a" sheetId="1" r:id="rId1"/>'
        '<sheet name="b" sheetId="2" state="hidden" r:id="rId2"/>'
        '<sheet name="c" sheetId="3" state="veryHidden" r:id="rId3"/>'
    )
    data = workbook(worksheet(), worksheet(), worksheet(), parts={"xl/workbook.xml": book(entries)})
    assert [(found.name, found.visible) for found in sheet.extract(data)] == [
        ("a", True),
        ("b", False),
        ("c", False),
    ]


def test_cells_keep_their_types_and_exact_numbers() -> None:
    shared = strings(
        "plain",
        "<si><r><t>rich </t></r><r><rPr/><t>text</t></r><rPh><t>ignored</t></rPh></si>",
        "line_x000D__x000A_break",
    )
    data = workbook(
        worksheet(
            row(
                1,
                cell("A1", "0", kind="s"),
                cell("B1", "1", kind="s"),
                cell("C1", " 2 ", kind="s"),
                '<c r="D1" t="inlineStr"><is><t>inline</t></is></c>',
                cell("E1", "0.1"),
                cell("F1", "1E-3", kind="n"),
                cell("G1", "-12345678901234567890.5"),
            ),
            row(
                2,
                cell("A2", "1", kind="b"),
                cell("B2", "0", kind="b"),
                cell("C2", "#DIV/0!", kind="e"),
                cell("D2", "joined", kind="str", formula="A1&B1"),
                cell("E2", "2024-03-01", kind="d"),
                cell("F2", "2024-03-01T10:30:00", kind="d"),
                cell("G2", "10:30:00", kind="d"),
            ),
        ),
        shared=shared,
    )
    assert values(data) == {
        "A1": "plain",
        "B1": "rich text",
        "C1": "line\r\nbreak",
        "D1": "inline",
        "E1": Decimal("0.1"),
        "F1": Decimal("0.001"),
        "G1": Decimal("-12345678901234567890.5"),
        "A2": True,
        "B2": False,
        "C2": CellError("#DIV/0!"),
        "D2": "joined",
        "E2": date(2024, 3, 1),
        "F2": datetime(2024, 3, 1, 10, 30),
        "G2": time(10, 30),
    }


def test_formulas_give_their_saved_value_and_their_text_on_request() -> None:
    data = workbook(
        worksheet(
            row(
                1,
                cell("A1", "3", formula="1+2"),
                cell("B1", formula="NOW()"),
                '<c r="C1"><f t="shared" si="0"/><v>4</v></c>',
                cell("D1"),
                '<c r="E1" t="inlineStr"/>',
                '<c r="F1" t="s"/><c r="G1" t="b"/><c r="H1" t="d"/>',
                '<c r="I1" t="e"/><c r="J1" t="str"/>',
            )
        )
    )
    (plain,) = sheet.extract(data)
    assert plain.cells == (Cell("A1", 1, 1, Decimal(3), None), Cell("C1", 1, 3, Decimal(4), None))
    (written,) = sheet.extract(data, formulas=True)
    assert written.cells == (
        Cell("A1", 1, 1, Decimal(3), "1+2"),
        Cell("B1", 1, 2, None, "NOW()"),
        Cell("C1", 1, 3, Decimal(4), "#REF!"),
    )


def test_an_empty_saved_value_is_no_value_and_keeps_its_formula() -> None:
    data = workbook(
        worksheet(
            row(
                1,
                cell("C1", "2"),
                '<c r="D1"><f>C1*2</f><v></v></c>',
                '<c r="E1" t="s"><v></v></c>',
                '<c r="F1" t="b"><v/></c>',
                '<c r="G1" t="str"><f>""</f><v></v></c>',
                '<c r="H1" t="e"><v/></c><c r="I1" t="d"><v/></c>',
            )
        )
    )
    (plain,) = sheet.extract(data)
    assert plain.cells == (Cell("C1", 1, 3, Decimal(2), None),)
    (written,) = sheet.extract(data, formulas=True)
    assert written.cells == (
        Cell("C1", 1, 3, Decimal(2), None),
        Cell("D1", 1, 4, None, "C1*2"),
        Cell("G1", 1, 7, None, '""'),
    )


def shared(reference: str, group: str | None, text: str = "", kind: str = "shared") -> str:
    """A cell of a shared formula group; only the cell that holds the text names its range."""
    named = "" if group is None else f' si="{group}"'
    return f'<c r="{reference}"><f t="{kind}"{named}>{text}</f><v>0</v></c>'


def test_shared_formulas_move_from_the_cell_holding_their_text() -> None:
    data = workbook(
        worksheet(
            row(1, shared("B1", "1"), shared("C1", "0", "A1*$A$1+SUM(A:A)")),
            row(2, shared("C2", "0"), shared("D2", "1", 'Data!C$2&amp;"A1"')),
            row(3, shared("C3", "0"), shared("A3", "0"), shared("D3", "2"), shared("E3", None)),
            row(4, shared("C4", "3", "A1", kind="array"), shared("D4", "3", kind="array")),
        )
    )
    (written,) = sheet.extract(data, formulas=True)
    assert {item.reference: item.formula for item in written.cells} == {
        "B1": 'Data!A$2&"A1"',
        "C1": "A1*$A$1+SUM(A:A)",
        "C2": "A2*$A$1+SUM(A:A)",
        "D2": 'Data!C$2&"A1"',
        "C3": "A3*$A$1+SUM(A:A)",
        "A3": "#REF!",
        "D3": "#REF!",
        "E3": "#REF!",
        "C4": "A1",
        "D4": None,
    }
    (plain,) = sheet.extract(data)
    assert {item.formula for item in plain.cells} == {None}


@pytest.mark.parametrize(
    ("formula", "rows", "columns", "expected"),
    [
        ("A1*2", 1, 1, "B2*2"),
        ("$A$1+A$1+$A1+a1", 1, 1, "$A$1+B$1+$A2+B2"),
        ("SUM(A1:B2)+LOG10(A1)", 1, 0, "SUM(A2:B3)+LOG10(A2)"),
        ('IF(A1>1,"x""A1",B1)', 0, 1, 'IF(B1>1,"x""A1",C1)'),
        ("'My A1'!A1+Sheet2!B2+[1]S!C3", 1, 0, "'My A1'!A2+Sheet2!B3+[1]S!C4"),
        ("Table1[[#This Row],[A1]]+T1[x]+named", 1, 1, "Table1[[#This Row],[A1]]+T1[x]+named"),
        ("A:A+1:1+$B:$B+$3:$3", 1, 1, "B:B+2:2+$B:$B+$3:$3"),
        ("ZZZZ1+A0+名A1+1.5E+3*#N/A+{1,2}", 1, 1, "ZZZZ1+A0+名A1+1.5E+3*#N/A+{1,2}"),
        ('"open', 1, 1, '"open'),
        ("T[x", 1, 1, "T[x"),
        ("A2", -1, 0, "A1"),
        ("A1", -1, 0, "#REF!"),
        ("XFD1", 0, 1, "#REF!"),
        ("A:A", 0, -1, "#REF!"),
        ("1:1", -1, 0, "#REF!"),
    ],
)
def test_a_formula_moves_its_relative_references_only(
    formula: str, rows: int, columns: int, expected: str
) -> None:
    assert _formulas.moved(formula, rows, columns) == expected


def test_cells_without_references_follow_the_one_before() -> None:
    data = workbook(
        worksheet(
            row(None, cell(None, "1"), cell(None, "2")),
            row(5, cell("C5", "3"), cell(None, "4")),
            row(None, cell(None, "5")),
        )
    )
    assert values(data) == {
        "A1": Decimal(1),
        "B1": Decimal(2),
        "C5": Decimal(3),
        "D5": Decimal(4),
        "A6": Decimal(5),
    }


def test_merged_ranges_are_listed_with_their_corners_in_order() -> None:
    data = workbook(worksheet(row(1, cell("A1", "1")), merged=("B3:A1", "c3", "$D$4:E5")))
    with pytest.raises(ValueError, match="'\\$D\\$4' is not a cell reference"):
        sheet.extract(data)
    fixed = workbook(worksheet(row(1, cell("A1", "1")), merged=("B3:A1", "c3", "XFD1:A1048576")))
    (found,) = sheet.extract(fixed)
    assert found.merged == ("A1:B3", "C3:C3", "A1:XFD1048576")


def test_one_sheet_is_read_by_name() -> None:
    data = workbook(
        worksheet(row(1, cell("A1", "1"))), worksheet(row(1, cell("A1", "2"))), names=("a", "b")
    )
    assert sheet.extract(data, name="b") == (
        Sheet("b", True, (Cell("A1", 1, 1, Decimal(2), None),), ()),
    )
    with pytest.raises(ValueError, match="^packs/xlsx/_workbook.py: name: the workbook has no"):
        sheet.extract(data, name="c")


def test_strict_documents_and_macro_workbooks_are_read_without_running_anything() -> None:
    links = relationships(("rId1", f"{STRICT_RELATIONSHIP}/worksheet", "worksheets/sheet1.xml"))
    strict = workbook(
        worksheet(row(1, cell("A1", "7")), namespace=STRICT),
        parts={"xl/_rels/workbook.xml.rels": links},
    )
    assert values(strict) == {"A1": Decimal(7)}
    macro_type = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
    macro = workbook(
        worksheet(row(1, cell("A1", "8"))),
        parts={
            "xl/vbaProject.bin": b"\xd0\xcf\x11\xe0 not run",
            "[Content_Types].xml": content_types({"xl/workbook.xml": macro_type}),
        },
    )
    assert values(macro) == {"A1": Decimal(8)}


def test_a_chart_sheet_is_listed_without_cells() -> None:
    links = relationships(("rId1", "chartsheet", "chartsheets/sheet1.xml"))
    data = workbook(
        worksheet(row(1, cell("A1", "1"))),
        names=("Chart",),
        parts={"xl/_rels/workbook.xml.rels": links, "xl/chartsheets/sheet1.xml": "<chartsheet/>"},
    )
    assert sheet.extract(data) == (Sheet("Chart", True, (), ()),)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (row(1, cell("A1", "1.2.3")), "A1: '1.2.3' is not a number"),
        (row(1, cell("A1", "1" * 65)), "A1: '1{64}' is not a number"),
        (row(1, cell("A1", "NaN")), "A1: 'NaN' is not a number"),
        (row(1, cell("A1", "5", kind="s")), "A1: '5' is no shared string"),
        (row(1, cell("A1", "x", kind="s")), "A1: 'x' is no shared string"),
        (row(1, cell("A1", "2", kind="b")), "A1: '2' is not a boolean"),
        (row(1, cell("A1", "1", kind="z")), "A1: 'z' is not a cell type"),
        (row(1, cell("A1", "2024-13-01", kind="d")), "A1: '2024-13-01' is not an ISO 8601"),
        (
            row(1, cell("A1", "2024-01-01" * 7, kind="d")),
            "A1: '(2024-01-01)+2024' is not an ISO 8601 date",
        ),
        (row(1, cell("AAAA1", "1")), "'AAAA1' is not a cell reference"),
        (row(1, cell("XFE1", "1")), "'XFE1' is not a cell reference"),
        (row(1, cell("A1048577", "1")), "'A1048577' is not a cell reference"),
        (row(1, cell("A0", "1")), "'A0' is not a cell reference"),
        ('<row r="x"/>', "'x' is not a row number"),
        ('<row r="1048577"/>', "'1048577' is not a row number"),
        (row(1, cell("A1", "1"), cell("A1", "2")), "cell A1 appears twice"),
    ],
)
def test_unreadable_cells_are_refused(body: str, message: str) -> None:
    data = workbook(worksheet(body), shared=strings("only"))
    prefix = "^packs/xlsx/(sheet|_references).py: xl/worksheets/sheet1.xml: "
    with pytest.raises(ValueError, match=prefix + message):
        sheet.extract(data)


def test_a_reference_error_names_the_references_module() -> None:
    with pytest.raises(ValueError, match="^packs/xlsx/_references.py: xl/worksheets/sheet1.xml"):
        sheet.extract(workbook(worksheet(row(1, cell("1A", "1")))))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (workbook(), "xl/workbook.xml: lists no sheets"),
        (
            workbook(
                worksheet(),
                parts={"xl/_rels/workbook.xml.rels": relationships(("rId1", "worksheet", "x"))},
            ),
            "xl/workbook.xml: sheet 'Sheet1': its part is missing",
        ),
        (
            workbook(worksheet(), parts={"[Content_Types].xml": content_types({})}),
            "xl/workbook.xml: content type 'application/xml' is not accepted here",
        ),
    ],
)
def test_workbooks_without_readable_sheets_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/xlsx/_workbook.py: {message}"):
        sheet.extract(data)


def test_the_sheet_count_and_text_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_workbook, "MAX_SHEETS", 2)
    with pytest.raises(ValueError, match="xl/workbook.xml: more than 2 sheets"):
        sheet.extract(workbook(worksheet(), worksheet(), worksheet()))
    monkeypatch.setattr(sheet, "MAX_CHARACTERS", 10)
    twice = worksheet(row(1, cell("A1", "0", kind="s"), cell("B1", "0", kind="s")))
    assert len(sheet.extract(workbook(twice, shared=strings("12345")))[0].cells) == 2
    with pytest.raises(ValueError, match="sheet1.xml: more than 10 characters of text"):
        sheet.extract(workbook(twice, shared=strings("123456")))
    late = worksheet(row(1, shared("A1", "0")), row(9, shared("A9", "0", "B9")))
    assert len(sheet.extract(workbook(late), formulas=True)[0].cells) == 2
    longer = worksheet(row(1, shared("A1", "0")), row(9, shared("A9", "0", "B100")))
    with pytest.raises(ValueError, match="sheet1.xml: more than 10 characters of text"):
        sheet.extract(workbook(longer), formulas=True)


def test_the_pack_exports_its_api() -> None:
    assert set(xlsx.__all__) == {"XlsxParser", "pack", "sheet", "table"}
