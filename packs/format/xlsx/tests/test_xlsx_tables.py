import hashlib
from decimal import Decimal

import pytest

from motif.agent.blocks import document
from motif.agent.blocks.document.service import MAX_PAGE_CHARS, MAX_PAGES
from motif.agent.sdk import Runtime
from motif.packs.xlsx import XlsxParser, parser, table
from motif.packs.xlsx.parser import MEDIA_TYPES
from motif.packs.xlsx.sheet import CellError
from motif.packs.xlsx.table import Table
from xlsx_support import MEDIA, cell, row, strings, workbook, worksheet

REPORT = workbook(
    worksheet(
        row(2, cell("B2", "0", kind="s"), cell("C2", "1", kind="s"), cell("D2", "x", kind="str")),
        row(3, cell("B3", "2", kind="s"), cell("C3", "1500.50")),
        row(4, cell("B4", "1", kind="b"), cell("C4", "#N/A", kind="e"), cell("D4", "3")),
        merged=("C2:D2", "A1:A2"),
    ),
    worksheet(),
    names=("Report", "Empty"),
    shared=strings("Item", "Amount", "line\tone\ntwo"),
)


def test_each_sheet_is_a_table_from_its_first_used_cell() -> None:
    assert table.extract(REPORT) == (
        Table(
            "Report",
            "B2",
            (
                ("Item", "Amount", None),
                ("line\tone\ntwo", Decimal("1500.50"), None),
                (True, CellError("#N/A"), Decimal(3)),
            ),
        ),
        Table("Empty", "A1", ()),
    )
    assert table.extract(REPORT, name="Empty") == (Table("Empty", "A1", ()),)


def test_merged_ranges_keep_only_their_top_left_value() -> None:
    data = workbook(
        worksheet(
            row(1, cell("A1", "1"), cell("B1", "2"), cell("C1", "3")),
            row(2, cell("A2", "4"), cell("B2", "5"), cell("C2", "6")),
            merged=("A1:B2", "C2:XFD1048576"),
        )
    )
    assert table.extract(data)[0].rows == (
        (Decimal(1), None, Decimal(3)),
        (None, None, Decimal(6)),
    )


def test_table_cells_are_limited_across_the_workbook(monkeypatch: pytest.MonkeyPatch) -> None:
    far = workbook(worksheet(row(1, cell("A1", "1")), row(2000, cell("ZZ2000", "2"))))
    with pytest.raises(ValueError, match="^packs/xlsx/table.py: data: tables with more than"):
        table.extract(far)
    monkeypatch.setattr(table, "MAX_TOTAL_CELLS", 4)
    square = worksheet(row(1, cell("A1", "1"), cell("B1", "1")), row(2, cell("A2", "1")))
    assert len(table.extract(workbook(square))) == 1
    with pytest.raises(ValueError, match="tables with more than 4 cells"):
        table.extract(workbook(square, square))
    merged = worksheet(row(1, cell("A1", "1"), cell("B1", "1")), merged=("A1:B1", "A1:B1"))
    with pytest.raises(ValueError, match="tables with more than 4 cells"):
        table.extract(workbook(merged))


def test_the_parser_is_a_document_parser_provider() -> None:
    found = XlsxParser()
    assert isinstance(found, document.ParserProvider)
    assert found.name == "xlsx" and XlsxParser("other").name == "other"
    assert repr(found) == "XlsxParser(name='xlsx')"
    assert MEDIA in MEDIA_TYPES and XlsxParser.media_types == MEDIA_TYPES


async def test_the_parser_gives_one_page_per_sheet() -> None:
    dated = workbook(
        worksheet(row(1, cell("A1", "2024-03-01", kind="d"), cell("B1", "0", kind="b")))
    )
    parsed = await XlsxParser().probe(document.ParseRequest(REPORT, MEDIA))
    assert parsed == document.ParsedDocument(
        hashlib.sha256(REPORT).hexdigest(),
        (
            document.ParsedPage(1, "Item\tAmount\t\nline one two\t1500.50\t\nTRUE\t#N/A\t3"),
            document.ParsedPage(2, ""),
        ),
    )
    assert (await XlsxParser().probe(document.ParseRequest(dated, MEDIA))).pages[0].text == (
        "2024-03-01\tFALSE"
    )


async def test_the_parser_refuses_other_media_types_and_page_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = XlsxParser()
    with pytest.raises(ValueError, match="'application/pdf' is not XLSX"):
        await found.parse(document.ParseRequest(REPORT, "application/pdf"))
    many = workbook(*[worksheet()] * (MAX_PAGES + 1))
    with pytest.raises(ValueError, match=f"sheets: more than {MAX_PAGES}, the page limit"):
        await found.parse(document.ParseRequest(many, MEDIA))
    monkeypatch.setattr(parser, "MAX_PAGE_CHARS", 12)
    exact = workbook(worksheet(row(1, cell("A1", "123456")), row(2, cell("A2", "12345"))))
    assert (await found.parse(document.ParseRequest(exact, MEDIA)))["pages"][0]["text"] == (
        "123456\n12345"
    )
    long = workbook(
        worksheet(row(1, cell("A1", "123456")), row(2, cell("A2", "123456"))),
        worksheet(row(1, cell("A1", "1234567890123"))),
    )
    assert (await found.parse(document.ParseRequest(long, MEDIA)))["pages"] == [
        {"number": 1, "text": "123456"},
        {"number": 2, "text": "123456"},
        {"number": 3, "text": "123456789012"},
        {"number": 4, "text": "3"},
    ]
    monkeypatch.setattr(parser, "MAX_PAGES", 3)
    with pytest.raises(ValueError, match="pages: more than 3, the page limit, of 12 characters"):
        await found.parse(document.ParseRequest(long, MEDIA))
    assert MAX_PAGE_CHARS > 12


async def test_a_long_sheet_is_cut_into_pages_at_row_ends() -> None:
    rows = [row(number, cell(f"A{number}", "1" * 60)) for number in range(1, 2001)]
    parsed = await XlsxParser().probe(document.ParseRequest(workbook(worksheet(*rows)), MEDIA))
    assert [len(page.text) for page in parsed.pages] == [61 * 1639 - 1, 61 * 361 - 1]
    assert {line for page in parsed.pages for line in page.text.split("\n")} == {"1" * 60}


async def test_document_parse_reads_xlsx_through_the_runtime() -> None:
    found = XlsxParser()
    runtime = Runtime.development(providers=[found])
    async with runtime.run("xlsx-test") as ctx:
        parsed = await document.parse(ctx, REPORT, provider=found, media_type=MEDIA)
    assert [page.number for page in parsed.pages] == [1, 2]
