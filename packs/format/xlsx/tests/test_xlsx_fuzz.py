import time

from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.xlsx import sheet, table
from xlsx_support import strings, styles, workbook

FUZZ = settings(max_examples=150, derandomize=True, database=None, deadline=None)
TIME_LIMIT_SECONDS = 5
SPREADSHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
PIECES = st.sampled_from(
    [
        "<sheetData>",
        "</sheetData>",
        "<row>",
        '<row r="3">',
        '<row r="0">',
        "</row>",
        "<c>",
        '<c r="B2">',
        '<c r="XFD1048576">',
        '<c t="s">',
        '<c t="b">',
        '<c t="d">',
        '<c t="e">',
        '<c t="inlineStr">',
        '<c s="1">',
        '<c s="2">',
        "</c>",
        "<v>",
        "</v>",
        "<is><t>x</t></is>",
        "<f>SUM(A1)</f>",
        '<mergeCells><mergeCell ref="A1:XFD1048576"/></mergeCells>',
        '<mergeCell ref="B2"/>',
        "0",
        "1",
        "45352.5",
        "1E+9999",
        "-",
        "2024-01-01",
        "#N/A",
        "&amp;",
        "&undefined;",
        "<![CDATA[7]]>",
        '<!DOCTYPE x [<!ENTITY a "aaaa">]>',
        "\x00",
        "<",
    ]
)
BODY = st.lists(PIECES, max_size=25).map("".join)


def read_or_refuse(data: bytes) -> None:
    started = time.perf_counter()
    for reader in (sheet.extract, table.extract):
        try:
            reader(data)
        except ValueError:
            pass
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


@FUZZ
@given(st.binary(min_size=1, max_size=300))
def test_arbitrary_bytes_are_refused_with_a_value_error(data: bytes) -> None:
    read_or_refuse(data)


@FUZZ
@given(BODY)
def test_a_sheet_of_near_valid_xml_is_read_or_refused(body: str) -> None:
    read_or_refuse(
        workbook(
            f'<worksheet xmlns="{SPREADSHEET}">{body}</worksheet>',
            shared=strings("a"),
            style=styles(0, 14, 22),
        )
    )


@FUZZ
@given(st.data())
def test_a_workbook_with_damaged_bytes_is_read_or_refused(data: st.DataObject) -> None:
    content = bytearray(
        workbook(
            f'<worksheet xmlns="{SPREADSHEET}"><sheetData><row><c><v>1</v></c></row>'
            "</sheetData></worksheet>"
        )
    )
    for _ in range(data.draw(st.integers(min_value=1, max_value=4), label="edits")):
        at = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[at] = data.draw(st.integers(min_value=0, max_value=255), label="byte")
    read_or_refuse(bytes(content))
