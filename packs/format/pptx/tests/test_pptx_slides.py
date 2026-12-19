import hashlib

import pytest

from package_support import content_types, relationships
from pptx_support import (
    MEDIA,
    NAMESPACES,
    cell,
    frame,
    group,
    notes,
    paragraph,
    presentation,
    shape,
    title,
)
from pptx_support import slide as page
from tystio.agent.blocks import document
from tystio.agent.blocks.document import MAX_PAGE_CHARS, MAX_PAGES
from tystio.agent.sdk import Runtime
from tystio.packs import pptx
from tystio.packs.pptx import PptxParser, _presentation, slide, table, text
from tystio.packs.pptx.parser import MEDIA_TYPES
from tystio.packs.pptx.slide import Slide

DECK = presentation(
    page(
        title("Quarterly report"),
        shape(
            paragraph("Revenue grew"), paragraph("Costs fell", "\n", "slightly"), placeholder=True
        ),
        shape(),
        shape(paragraph("")),
        frame([cell("Item"), cell("Amount")], [cell("Total"), cell("1,500")]),
        "<p:pic/><p:cxnSp/>",
    ),
    page(
        shape(paragraph("Agenda"), kind="ctrTitle"),
        shape(paragraph("Subtitle"), kind="subTitle"),
        group(shape(paragraph("grouped")), group(shape(paragraph("deeper")))),
        show="0",
    ),
    page(),
    notes_parts={
        1: notes(
            shape(paragraph("image"), kind="sldImg"),
            shape(paragraph("Say hello"), placeholder=True),
            shape(paragraph("1"), kind="sldNum"),
        )
    },
)


def test_slides_come_in_show_order_with_titles_content_and_notes() -> None:
    assert slide.extract(DECK) == (
        Slide(
            1,
            "Quarterly report",
            (
                "Revenue grew\nCosts fell\nslightly",
                (("Item", "Amount"), ("Total", "1,500")),
            ),
            None,
            False,
        ),
        Slide(2, "Agenda", ("Subtitle", "grouped", "deeper"), None, True),
        Slide(3, None, (), None, False),
    )
    assert [found.notes for found in slide.extract(DECK, notes=True)] == ["Say hello", None, None]


def test_text_reads_each_slide_from_its_title_down() -> None:
    assert text.extract(DECK) == (
        "Quarterly report\nRevenue grew\nCosts fell\nslightly\nItem\tAmount\nTotal\t1,500\n"
        "Agenda\nSubtitle\ngrouped\ndeeper"
    )
    assert text.extract(DECK, notes=True).split("\n")[6] == "Say hello"


def test_a_second_title_is_content_and_fields_are_read() -> None:
    field = (
        '<a:p><a:fld id="x" type="slidenum"><a:t>7</a:t></a:fld><a:r><a:t> of 9</a:t></a:r></a:p>'
    )
    deck = presentation(page(title("first"), title("second"), shape(field)))
    assert slide.extract(deck)[0].content == ("second", "7 of 9")


def test_tables_put_a_merged_cell_at_its_first_cell() -> None:
    grid = frame(
        [cell("A", gridSpan="2"), cell("hidden", hMerge="1"), cell("B", rowSpan="2")],
        [cell("C"), cell("D"), cell("x", vMerge="true")],
        [cell("E\tF")],
    )
    deck = presentation(page(grid), page(frame()))
    assert table.extract(deck) == (
        (("A", "", "B"), ("C", "D", ""), ("E\tF", "", "")),
        (),
    )
    assert text.extract(deck) == "A\t\tB\nC\tD\t\nE F\t\t"


def test_notes_without_a_tree_are_empty_and_slides_without_one_have_no_content() -> None:
    bare = f"<p:sld {NAMESPACES}/>"
    deck = presentation(bare, notes_parts={1: f"<p:notes {NAMESPACES}/>"})
    assert slide.extract(deck, notes=True) == (Slide(1, None, (), "", False),)


def test_groups_and_tables_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    nested = shape(paragraph("core"))
    for _ in range(slide.MAX_DEPTH):
        nested = group(nested)
    with pytest.raises(ValueError, match="^packs/pptx/slide.py: grpSp: groups nested more than 32"):
        slide.extract(presentation(page(nested)))
    monkeypatch.setattr(slide, "MAX_CELLS", 3)
    with pytest.raises(ValueError, match="^packs/pptx/slide.py: tbl: more than 3 cells"):
        slide.extract(presentation(page(frame([cell(), cell()], [cell(), cell()]))))
    with pytest.raises(ValueError, match="tbl: more than 3 cells"):
        slide.extract(presentation(page(frame([cell()], [cell(), cell()]))))
    monkeypatch.setattr(slide, "MAX_TOTAL_CELLS", 5)
    two = frame([cell(), cell()])
    assert len(table.extract(presentation(page(two, two)))) == 2
    with pytest.raises(ValueError, match="^packs/pptx/slide.py: data: tables with more than 5"):
        slide.extract(presentation(page(two, two, two)))
    monkeypatch.setattr(table, "MAX_TABLES", 2)
    with pytest.raises(ValueError, match="^packs/pptx/table.py: data: more than 2 tables"):
        table.extract(presentation(page(frame([cell()])), page(frame([cell()]), frame([cell()]))))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (
            presentation(page(), parts={"ppt/_rels/presentation.xml.rels": relationships()}),
            "ppt/presentation.xml: slide 1: its part is missing",
        ),
        (
            presentation(page(), parts={"[Content_Types].xml": content_types({})}),
            "ppt/presentation.xml: content type 'application/xml' is not accepted here",
        ),
        (b"PK", "data: not a ZIP archive"),
    ],
)
def test_presentations_without_readable_slides_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/pptx/_presentation.py: {message}"):
        slide.extract(data)


def test_the_slide_count_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_presentation, "MAX_SLIDES", 2)
    assert len(slide.extract(presentation(page(), page()))) == 2
    with pytest.raises(ValueError, match="ppt/presentation.xml: more than 2 slides"):
        slide.extract(presentation(page(), page(), page()))


def test_the_parser_is_a_document_parser_provider() -> None:
    parser = PptxParser()
    assert isinstance(parser, document.ParserProvider)
    assert parser.name == "pptx" and PptxParser("other").name == "other"
    assert repr(parser) == "PptxParser(name='pptx', notes=False)"
    assert PptxParser(notes=True).notes
    assert MEDIA in MEDIA_TYPES and PptxParser.media_types == MEDIA_TYPES
    with pytest.raises(ValueError, match="name: must be a non-empty string"):
        PptxParser("")


async def test_the_parser_gives_one_page_per_slide() -> None:
    parsed = await PptxParser().probe(document.ParseRequest(DECK, MEDIA))
    assert parsed == document.ParsedDocument(
        hashlib.sha256(DECK).hexdigest(),
        (
            document.ParsedPage(
                1,
                "Quarterly report\nRevenue grew\nCosts fell\nslightly\nItem\tAmount\nTotal\t1,500",
            ),
            document.ParsedPage(2, "Agenda\nSubtitle\ngrouped\ndeeper"),
            document.ParsedPage(3, ""),
        ),
    )
    with_notes = await PptxParser(notes=True).probe(document.ParseRequest(DECK, MEDIA))
    assert with_notes.pages[0].text.endswith("Total\t1,500\nSay hello")


async def test_the_parser_refuses_other_media_types_and_page_limits() -> None:
    parser = PptxParser()
    with pytest.raises(ValueError, match="'application/pdf' is not PPTX"):
        await parser.parse(document.ParseRequest(DECK, "application/pdf"))
    many = presentation(*[page()] * (MAX_PAGES + 1))
    with pytest.raises(ValueError, match=f"slides: more than {MAX_PAGES}, the page limit"):
        await parser.parse(document.ParseRequest(many, MEDIA))
    long = presentation(page(shape(paragraph("x" * (MAX_PAGE_CHARS + 1)))))
    with pytest.raises(ValueError, match=f"slide 1: more than {MAX_PAGE_CHARS} characters"):
        await parser.parse(document.ParseRequest(long, MEDIA))


async def test_document_parse_reads_pptx_through_the_runtime() -> None:
    parser = PptxParser()
    runtime = Runtime.development(providers=[parser])
    async with runtime.run("pptx-test") as ctx:
        parsed = await document.parse(ctx, DECK, provider=parser, media_type=MEDIA)
    assert [page.number for page in parsed.pages] == [1, 2, 3]


def test_the_pack_exports_its_api() -> None:
    assert set(pptx.__all__) == {"PptxParser", "pack", "slide", "table", "text"}
