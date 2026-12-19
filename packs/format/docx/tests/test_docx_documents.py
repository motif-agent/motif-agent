import hashlib

import pytest

from docx_support import (
    MEDIA,
    WORD,
    cell,
    document,
    numbering,
    para,
    run,
    style,
    styles,
    table,
    tablerow,
)
from package_support import content_types
from tystio.agent.blocks import document as blocks
from tystio.agent.blocks.document import MAX_PAGE_CHARS, MAX_PAGES
from tystio.agent.sdk import Runtime
from tystio.packs import docx
from tystio.packs.docx import DocxParser, _walk, body, text
from tystio.packs.docx import parser as docx_parser
from tystio.packs.docx import table as tables
from tystio.packs.docx.body import ListItem, Paragraph
from tystio.packs.docx.parser import MEDIA_TYPES

SIMPLE = document(para("Title"), para("First ", "paragraph"), para("Second"))


def test_text_is_the_body_in_reading_order() -> None:
    assert text.extract(SIMPLE) == "Title\nFirst paragraph\nSecond"


def test_runs_links_and_insertions_are_read_and_the_rest_skipped() -> None:
    inline = (
        "<w:p><w:r><w:t>a</w:t><w:tab/><w:t>b</w:t><w:br/><w:t>c</w:t><w:cr/>"
        "<w:noBreakHyphen/><w:softHyphen/><w:ptab/><w:t/></w:r>"
        '<w:hyperlink r:id="rId9">' + run("link") + "</w:hyperlink>"
        "<w:ins>" + run("+new") + "</w:ins>"
        "<w:del><w:r><w:delText>gone</w:delText></w:r></w:del>"
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>PAGE</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + run("7") + "<w:r><w:fldChar/></w:r>"
        '<w:r><w:footnoteReference w:id="1"/></w:r>'
        "<w:r><w:drawing><w:txbxContent><w:p>"
        + run("box")
        + "</w:p></w:txbxContent></w:drawing></w:r>"
        "<w:sdt><w:sdtContent>" + run(" control") + "</w:sdtContent></w:sdt>"
        "<w:smartTag><w:customXml>" + run(" tag") + "</w:customXml></w:smartTag>"
        "</w:p>"
    )
    assert text.extract(document(inline)) == "a\tb\nc\n-\tlink+new7 control tag"


RUBY = (
    '<w:r><w:ruby><w:rubyPr><w:lid w:val="ja-JP"/></w:rubyPr>'
    "<w:rt>" + run("かんじ") + "</w:rt><w:rubyBase>" + run("漢字") + "</w:rubyBase>"
    "</w:ruby></w:r>"
)


def test_ruby_reads_its_base_text_and_skips_the_reading_guide() -> None:
    line = "<w:p>" + run("私は") + RUBY + run("を書く") + "</w:p>"
    data = document(line, table(tablerow(cell(line))))
    assert text.extract(data) == "私は漢字を書く\n私は漢字を書く"
    assert tables.extract(data) == ((("私は漢字を書く",),),)


def test_content_controls_around_paragraphs_and_tables_are_read_through() -> None:
    wrapped = (
        "<w:sdt><w:sdtPr/><w:sdtContent>"
        + para("in control")
        + "<w:customXml>"
        + table(tablerow(cell(para("cell"))))
        + "</w:customXml></w:sdtContent></w:sdt>"
        + "<w:bookmarkStart/>"
    )
    assert text.extract(document(wrapped, para("after"))) == "in control\ncell\nafter"


def test_paragraphs_carry_style_names_and_heading_levels() -> None:
    style_part = styles(
        style("Title", "Title"),
        style("Heading1", "heading 1", outline=0),
        style("Custom", "My heading", based="Heading1"),
        style("Named", "Heading 3"),
        style("Body", "Body Text", outline=9),
        style("Loop", "Loop", based="Loop"),
        style("Heading1", "duplicate", outline=4),
        style("Strong", "Strong", kind="character", outline=1),
        style("Plain", kind=None),
        "<w:style/>",
        "<w:docDefaults/>",
    )
    data = document(
        para("t", style="Title"),
        para("h1", style="Heading1"),
        para("custom", style="Custom"),
        para("named", style="Named"),
        para("body", style="Body"),
        para("loop", style="Loop"),
        para("direct", style="Title", outline=2),
        para("body over heading", style="Heading1", outline=9),
        para("out of range", style="Heading1", outline=10),
        para("missing", style="Absent"),
        para("plain", style="Plain"),
        para("character", style="Strong"),
        para("none"),
        style_part=style_part,
    )
    assert [(p.style, p.heading) for p in paragraphs(data)] == [
        ("Title", None),
        ("heading 1", 1),
        ("My heading", 1),
        ("Heading 3", 3),
        ("Body Text", None),
        ("Loop", None),
        ("Title", 3),
        ("heading 1", None),
        ("heading 1", 1),
        ("Absent", None),
        ("Plain", None),
        ("Strong", None),
        (None, None),
    ]


def paragraphs(data: bytes) -> list[Paragraph]:
    return [block for block in body.extract(data) if isinstance(block, Paragraph)]


def test_list_items_carry_their_level_and_whether_they_are_numbered() -> None:
    lists = numbering(
        {"0": {0: "bullet", 1: "decimal"}, "1": {0: None, 1: "none"}, "2": {}},
        {"1": "0", "2": "1", "3": "2", "4": "9"},
    ).replace("</w:numbering>", '<w:abstractNum><w:lvl w:ilvl="x"/></w:abstractNum></w:numbering>')
    style_part = styles(style("ListBullet", "List Bullet", listed="1"))
    data = document(
        para("bullet", listed=("1", 0)),
        para("numbered", listed=("1", 1)),
        para("default format", listed=("2", None)),
        para("no number", listed=("2", 1)),
        para("by style", style="ListBullet"),
        para("by style", style="ListBullet").replace(
            '<w:pStyle w:val="ListBullet"/>',
            '<w:pStyle w:val="ListBullet"/><w:numPr><w:ilvl w:val="1"/></w:numPr>',
        ),
        para("undefined level", listed=("3", 0)),
        para("unknown list", listed=("4", 0)),
        para("off", style="ListBullet", listed=("0", 0)),
        para("plain"),
        style_part=style_part,
        numbering_part=lists,
    )
    assert [p.item for p in paragraphs(data)] == [
        ListItem(1, False),
        ListItem(2, True),
        ListItem(1, True),
        ListItem(2, False),
        ListItem(1, False),
        ListItem(2, True),
        None,
        None,
        None,
        None,
    ]
    assert paragraphs(document(para("x", listed=("1", 0))))[0].item is None


def test_tables_are_grids_with_merged_cells_at_their_first_cell() -> None:
    grid = table(
        tablerow(cell(para("A"), merge="restart"), cell(para("B"), span=2)),
        tablerow(cell(para("hidden"), merge=""), cell(para("C")), cell(para("D"))),
        tablerow(cell(para("E")), before=1),
        "<w:sdt><w:sdtContent>"
        + tablerow(cell(para("F")), "<w:bookmarkEnd/>")
        + "</w:sdtContent></w:sdt>",
    )
    data = document(para("before"), grid, para("after"))
    assert tables.extract(data) == ((("A", "B", ""), ("", "C", "D"), ("", "E", ""), ("F", "", "")),)
    assert text.extract(data) == "before\nA\tB\t\n\tC\tD\n\tE\t\nF\t\t\nafter"


def test_a_nested_table_is_read_once_as_lines_of_its_cell() -> None:
    inner = table(tablerow(cell(para("i1")), cell(para("i2"))))
    data = document(
        table(
            tablerow(
                cell(
                    para(
                        "outer",
                    ),
                    para("two\tparts"),
                    inner,
                )
            )
        )
    )
    assert tables.extract(data) == ((("outer\ntwo\tparts\ni1\ti2",),),)
    assert text.extract(data) == "outer two parts i1 i2"


def test_a_document_without_tables_or_paragraphs_has_none() -> None:
    assert tables.extract(SIMPLE) == ()
    assert body.extract(document()) == ()
    assert tables.extract(document(table())) == ((),)


def test_tables_nested_too_deep_or_too_large_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    nested = para("core")
    for _ in range(_walk.MAX_DEPTH + 1):
        nested = table(tablerow(cell(nested)))
    with pytest.raises(ValueError, match="^packs/docx/_walk.py: tbl: tables nested more than 32"):
        text.extract(document(nested))
    with pytest.raises(ValueError, match="^packs/docx/_walk.py: tbl: more than 100000 cells"):
        text.extract(document(table(tablerow(cell(para("x"), span=100_001)))))
    with pytest.raises(ValueError, match="tbl: more than 100000 cells"):
        text.extract(document(table(tablerow(cell(para("x")), before=100_000))))
    tall = table(*[tablerow(cell(para("x")))] * 3, tablerow(cell(para("x"), span=50_000)))
    with pytest.raises(ValueError, match="tbl: more than 100000 cells"):
        text.extract(document(tall))
    wide = table(tablerow(cell(para("x"), span=90_000)))
    with pytest.raises(ValueError, match="^packs/docx/_walk.py: data: tables with more than"):
        tables.extract(document(*[wide] * 12))
    monkeypatch.setattr(tables, "MAX_TABLES", 2)
    small = table(tablerow(cell(para("x"))))
    assert len(tables.extract(document(small, small))) == 2
    with pytest.raises(ValueError, match="^packs/docx/table.py: data: more than 2 tables"):
        tables.extract(document(small, small, small))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (
            document(parts={"word/document.xml": f'<w:document xmlns:w="{WORD}"/>'}),
            "_document.py: word/document.xml: the document has no body",
        ),
        (
            document(parts={"[Content_Types].xml": content_types({})}),
            "_document.py: word/document.xml: content type 'application/xml' is not accepted",
        ),
        (b"not a zip", "_document.py: data: not a ZIP archive"),
    ],
)
def test_documents_that_are_not_word_documents_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/docx/{message}"):
        text.extract(data)


def test_the_parser_is_a_document_parser_provider() -> None:
    parser = DocxParser()
    assert isinstance(parser, blocks.ParserProvider)
    assert parser.name == "docx" and DocxParser("other").name == "other"
    assert repr(parser) == "DocxParser(name='docx')"
    assert MEDIA in MEDIA_TYPES and DocxParser.media_types == MEDIA_TYPES


async def test_the_parser_gives_one_page_per_section() -> None:
    data = document(
        para("one", section=True),
        table(tablerow(cell(para("a")), cell(para("b")))),
        para("two", section=True),
    )
    parsed = await DocxParser().probe(blocks.ParseRequest(data, MEDIA))
    assert parsed == blocks.ParsedDocument(
        hashlib.sha256(data).hexdigest(),
        (blocks.ParsedPage(1, "one"), blocks.ParsedPage(2, "a\tb\ntwo")),
    )
    assert len((await DocxParser().probe(blocks.ParseRequest(document(), MEDIA))).pages) == 1


async def test_the_parser_refuses_other_media_types_and_page_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = DocxParser()
    with pytest.raises(ValueError, match="'application/pdf' is not DOCX"):
        await parser.parse(blocks.ParseRequest(SIMPLE, "application/pdf"))
    many = document(*[para(str(index), section=True) for index in range(MAX_PAGES + 1)])
    with pytest.raises(ValueError, match=f"sections: more than {MAX_PAGES}, the page limit"):
        await parser.parse(blocks.ParseRequest(many, MEDIA))
    monkeypatch.setattr(docx_parser, "MAX_PAGE_CHARS", 3)
    monkeypatch.setattr(docx_parser, "MAX_PAGES", 2)
    assert (await parser.parse(blocks.ParseRequest(document(para("ab"), para("cd")), MEDIA))) == {
        "pages": [{"number": 1, "text": "ab"}, {"number": 2, "text": "cd"}]
    }
    with pytest.raises(ValueError, match="pages: more than 2, the page limit, of 3 characters"):
        await parser.parse(blocks.ParseRequest(document(para("abcdefg")), MEDIA))


async def test_a_long_section_is_cut_into_pages_at_line_ends() -> None:
    lines = [para("a" * 40_000)] * 3
    long = document(*lines, para("x" * (MAX_PAGE_CHARS + 1), section=True), para("z"))
    parsed = await DocxParser().probe(blocks.ParseRequest(long, MEDIA))
    assert [page.text for page in parsed.pages] == [
        "a" * 40_000 + "\n" + "a" * 40_000,
        "a" * 40_000,
        "x" * MAX_PAGE_CHARS,
        "x",
        "z",
    ]


async def test_document_parse_reads_docx_through_the_runtime() -> None:
    parser = DocxParser()
    runtime = Runtime.development(providers=[parser])
    async with runtime.run("docx-test") as ctx:
        parsed = await blocks.parse(ctx, SIMPLE, provider=parser, media_type=MEDIA)
    assert [page.text for page in parsed.pages] == ["Title\nFirst paragraph\nSecond"]


def test_the_pack_exports_its_api() -> None:
    assert set(docx.__all__) == {"DocxParser", "body", "pack", "table", "text"}
