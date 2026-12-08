import hashlib
import io
import zipfile

import pytest

from motif.agent.blocks import document
from motif.agent.blocks.parse_document.service import MAX_PAGE_CHARS, MAX_PAGES
from motif.agent.sdk import Runtime
from motif.packs import hwpx
from motif.packs.hwpx import HwpxParser, _archive, _body, table, text
from motif.packs.hwpx.parser import MEDIA_TYPES

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP2016 = "http://www.hancom.co.kr/hwpml/2016/paragraph"
OPF = "http://www.idpf.org/2007/opf/"
HWPX = "application/hwp+zip"


def para(*texts: str) -> str:
    runs = "".join(f'<hp:run charPrIDRef="0"><hp:t>{value}</hp:t></hp:run>' for value in texts)
    return f'<hp:p id="0" paraPrIDRef="0" styleIDRef="0">{runs}<hp:linesegarray/></hp:p>'


def cell(content: str, row: int | None = None, col: int | None = None, **span: int) -> str:
    address = "" if row is None else f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
    spans = (
        f'<hp:cellSpan colSpan="{span.get("cols", 1)}" rowSpan="{span.get("rows", 1)}"/>'
        if span
        else ""
    )
    return f"<hp:tc><hp:subList>{content}</hp:subList>{address}{spans}</hp:tc>"


def grid(*rows: str) -> str:
    body = "".join(f"<hp:tr>{row}</hp:tr>" for row in rows)
    return f'<hp:tbl rowCnt="{len(rows)}"><hp:sz/>{body}</hp:tbl>'


def tabled(*rows: str, before: str = "", after: str = "") -> str:
    head = f"<hp:t>{before}</hp:t>" if before else ""
    tail = f"<hp:t>{after}</hp:t>" if after else ""
    return f"<hp:p><hp:run>{head}{grid(*rows)}{tail}</hp:run></hp:p>"


def section(*paragraphs: str, paragraph: str = HP) -> str:
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{paragraph}">{"".join(paragraphs)}</hs:sec>'
    )


def manifest(*hrefs: str, spine: tuple[str, ...] | None = None) -> str:
    items = "".join(
        f'<opf:item id="section{index}" href="{href}" media-type="application/xml"/>'
        for index, href in enumerate(hrefs)
    )
    order = [f"section{index}" for index in range(len(hrefs))] if spine is None else spine
    refs = "".join(f'<opf:itemref idref="{ref}" linear="yes"/>' for ref in order)
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><opf:package xmlns:opf="{OPF}">'
        '<opf:manifest><opf:item id="header" href="Contents/header.xml"/>'
        f'{items}</opf:manifest><opf:spine><opf:itemref idref="header"/>{refs}</opf:spine>'
        "</opf:package>"
    )


def build(parts: dict[str, str | bytes], *, mimetype: str | None = HWPX) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        if mimetype is not None:
            archive.writestr("mimetype", mimetype, compress_type=zipfile.ZIP_STORED)
        for name, content in parts.items():
            archive.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def make(*sections: str, spine: tuple[str, ...] | None = None) -> bytes:
    names = [f"Contents/section{index}.xml" for index in range(len(sections))]
    parts: dict[str, str | bytes] = {"Contents/content.hpf": manifest(*names, spine=spine)}
    parts.update(zip(names, sections, strict=True))
    return build(parts)


SIMPLE = make(section(para("첫 문단"), para("둘째", " 문단")), section(para("다음 구역")))


# text.extract


def test_text_follows_the_manifest_reading_order_across_sections() -> None:
    assert text.extract(SIMPLE) == "첫 문단\n둘째 문단\n다음 구역"
    reversed_ = make(section(para("A")), section(para("B")), spine=("section1", "section0"))
    assert text.extract(reversed_) == "B\nA"


def test_without_a_spine_the_manifest_item_order_is_used() -> None:
    hpf = manifest("Contents/section1.xml", "Contents/section0.xml", spine=())
    data = build(
        {
            "Contents/content.hpf": hpf.replace('<opf:itemref idref="header"/>', ""),
            "Contents/section0.xml": section(para("zero")),
            "Contents/section1.xml": section(para("one")),
        }
    )
    assert text.extract(data) == "one\nzero"


def test_hrefs_relative_to_contents_and_absolute_ones_resolve() -> None:
    data = build(
        {
            "Contents/content.hpf": manifest("section0.xml", "/Contents/section1.xml"),
            "Contents/section0.xml": section(para("a")),
            "Contents/section1.xml": section(para("b")),
        }
    )
    assert text.extract(data) == "a\nb"


def test_empty_paragraphs_give_empty_lines_and_inline_marks_become_characters() -> None:
    inline = (
        "<hp:p><hp:run><hp:t>a<hp:tab/>b<hp:lineBreak/>c<hp:nbSpace/>d<hp:fwSpace/>e"
        "<hp:hyphen/>f<hp:markpenBegin/>g</hp:t><hp:ctrl/></hp:run></hp:p>"
    )
    empty = "<hp:p><hp:run/></hp:p><hp:p/><hp:p><hp:run><hp:t/></hp:run></hp:p>"
    data = make(section(para("x"), empty, inline))
    assert text.extract(data) == "x\n\n\n\na\tb\nc d e-fg"


def test_namespace_versions_are_read_by_local_name() -> None:
    data = make(section(para("2016"), paragraph=HP2016))
    assert text.extract(data) == "2016"


def test_tables_in_text_are_tab_separated_rows_with_merged_cells_once() -> None:
    table_paragraph = tabled(
        cell(para("이름"), 0, 0) + cell(para("값"), 0, 1),
        cell(para("합계", "!") + para("둘째 줄"), 1, 0, cols=2),
        before="앞",
        after="뒤",
    )
    only_table = tabled(cell(para("x")))
    data = make(section(para("시작"), table_paragraph, only_table))
    assert text.extract(data) == "시작\n앞\n이름\t값\n합계! 둘째 줄\n뒤\nx"


def test_a_table_directly_in_a_paragraph_is_read_too() -> None:
    data = make(section(f"<hp:p>{grid(cell(para('a')) + cell(para('b')))}</hp:p>"))
    assert text.extract(data) == "a\tb"


# table.extract


def test_tables_are_grids_with_spans_put_at_the_top_left() -> None:
    first = tabled(
        cell(para("A"), 0, 0, rows=2) + cell(para("B"), 0, 1) + cell(para("C"), 0, 2),
        cell(para("D"), 1, 1, cols=2),
        cell(para("E"), 2, 0) + cell(para("F", "f") + para("G"), 2, 1),
    )
    second = tabled(cell(para("only")))
    data = make(section(first), section(para("between"), second))
    assert table.extract(data) == (
        (("A", "B", "C"), ("", "D", ""), ("E", "Ff\nG", "")),
        (("only",),),
    )


def test_without_cell_addresses_cells_fill_the_next_free_column() -> None:
    spans_on_cells = (
        '<hp:tc rowSpan="2"><hp:subList>' + para("A") + "</hp:subList></hp:tc>"
        '<hp:tc colSpan="x"><hp:subList>' + para("B") + "</hp:subList></hp:tc>"
    )
    data = make(section(tabled(spans_on_cells, cell(para("C")), cell(para("D")) + cell(para("E")))))
    assert table.extract(data) == ((("A", "B"), ("", "C"), ("D", "E")),)


def test_nested_tables_come_after_their_parent_and_render_as_rows_in_the_cell() -> None:
    inner = tabled(cell(para("i1")) + cell(para("i2")))
    data = make(section(tabled(cell(para("outer") + inner))))
    assert table.extract(data) == ((("outer\ni1\ti2",),), (("i1", "i2"),))
    assert text.extract(data) == "outer i1 i2"


def test_a_document_without_tables_has_none() -> None:
    assert table.extract(SIMPLE) == ()


def test_tables_nested_too_deep_or_too_large_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    nested = para("core")
    for _ in range(_body.MAX_DEPTH + 1):
        nested = tabled(cell(nested))
    deep = make(section(nested))
    with pytest.raises(ValueError, match="nested more than"):
        text.extract(deep)
    huge = make(section(tabled(cell(para("x"), 0, 0, rows=1000, cols=1000))))
    with pytest.raises(ValueError, match="more than 100000 cells"):
        table.extract(huge)
    monkeypatch.setattr(_body, "MAX_CELLS", 4)
    overlapping = make(section(tabled(cell(para("a"), 0, 0, cols=2) * 3)))
    with pytest.raises(ValueError, match="more than 4 cells"):
        table.extract(overlapping)


# refused or broken input


def test_non_zip_and_empty_input_are_refused() -> None:
    with pytest.raises(ValueError, match="not a ZIP archive"):
        text.extract(b"%PDF-1.7 not a zip")
    with pytest.raises(ValueError, match="non-empty bytes"):
        text.extract(b"")
    with pytest.raises(ValueError, match="non-empty bytes"):
        table.extract("text")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (build({"Contents/content.hpf": manifest()}, mimetype=None), "mimetype: missing part"),
        (build({}, mimetype="application/zip"), "is not 'application/hwp\\+zip'"),
        (build({"Contents/section0.xml": section(para("a"))}), "content.hpf: missing part"),
        (build({"Contents/content.hpf": manifest()}), "lists no sections"),
        (
            build({"Contents/content.hpf": manifest("Contents/section0.xml")}),
            "section0.xml: part listed in the manifest is missing",
        ),
        (
            build({"Contents/content.hpf": manifest("../section0.xml")}),
            "points outside the archive",
        ),
        (
            build(
                {
                    "Contents/content.hpf": manifest("Contents/section0.xml"),
                    "Contents/section0.xml": "<hs:sec><unclosed>",
                }
            ),
            "malformed XML",
        ),
        (
            build(
                {
                    "Contents/content.hpf": manifest("Contents/section0.xml"),
                    "Contents/section0.xml": "﻿<a/>".encode("utf-16"),
                }
            ),
            "XML must be UTF-8",
        ),
    ],
)
def test_missing_or_corrupt_parts_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        text.extract(data)


@pytest.mark.parametrize("declaration", ["<!DOCTYPE sec>", '<!ENTITY e "x">'])
def test_doctype_and_entity_declarations_are_refused(declaration: str) -> None:
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        '<!ENTITY lol2 "&lol;&lol;&lol;&lol;">]><lolz>&lol2;</lolz>'
    )
    for content in (bomb, f'<?xml version="1.0"?>{declaration}<sec/>'):
        data = build(
            {
                "Contents/content.hpf": manifest("Contents/section0.xml"),
                "Contents/section0.xml": content,
            }
        )
        with pytest.raises(ValueError, match="DOCTYPE and ENTITY declarations are refused"):
            text.extract(data)


def test_a_corrupt_compressed_part_is_refused() -> None:
    data = bytearray(make(section(para("x" * 2000))))
    start = data.index(b"Contents/section0.xml") + len("Contents/section0.xml")
    data[start + 10 : start + 40] = bytes(30)
    with pytest.raises(ValueError, match="corrupt part"):
        text.extract(bytes(data))


def test_oversize_archives_and_parts_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="larger than"):
        text.extract(b"\0" * (_archive.MAX_BYTES + 1))
    large = make(section(para("x" * 5000)))
    monkeypatch.setattr(_archive, "MAX_PART_BYTES", 4096)
    with pytest.raises(ValueError, match="part is larger than 4096 bytes"):
        text.extract(large)


def test_a_part_larger_than_its_header_says_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    data = make(section(para("x" * 5000)))
    original = zipfile.ZipFile.getinfo

    def lying(self: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
        info = original(self, name)
        if name.endswith("section0.xml"):
            info.file_size = 10
        return info

    monkeypatch.setattr(zipfile.ZipFile, "getinfo", lying)
    with pytest.raises(ValueError, match="section0.xml: corrupt part"):
        text.extract(data)


def test_total_size_entries_and_sections_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_archive, "MAX_TOTAL_BYTES", 1000)
    with pytest.raises(ValueError, match="more than 1000 bytes uncompressed"):
        text.extract(make(section(para("x" * 600)), section(para("y" * 600))))
    monkeypatch.setattr(_archive, "MAX_ENTRIES", 2)
    with pytest.raises(ValueError, match="more than 2 archive entries"):
        text.extract(SIMPLE)
    monkeypatch.setattr(_archive, "MAX_ENTRIES", 100)
    monkeypatch.setattr(_archive, "MAX_SECTIONS", 1)
    with pytest.raises(ValueError, match="more than 1 sections"):
        text.extract(SIMPLE)


# HwpxParser through document.parse


def test_the_parser_is_a_document_parser_provider() -> None:
    parser = HwpxParser()
    assert isinstance(parser, document.ParserProvider)
    assert parser.name == "hwpx" and HwpxParser("other").name == "other"
    assert repr(parser) == "HwpxParser(name='hwpx')"
    assert HWPX in MEDIA_TYPES


async def test_the_parser_gives_one_page_per_section() -> None:
    parsed = await HwpxParser().probe(document.ParseRequest(SIMPLE, HWPX))
    assert parsed == document.ParsedDocument(
        hashlib.sha256(SIMPLE).hexdigest(),
        (document.ParsedPage(1, "첫 문단\n둘째 문단"), document.ParsedPage(2, "다음 구역")),
    )


async def test_the_parser_refuses_other_media_types_and_page_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = HwpxParser()
    with pytest.raises(ValueError, match="'application/pdf' is not HWPX"):
        await parser.parse(document.ParseRequest(SIMPLE, "application/pdf"))
    many = make(*[section(para(str(index))) for index in range(MAX_PAGES + 1)])
    with pytest.raises(ValueError, match=f"more than {MAX_PAGES}, the page limit"):
        await parser.parse(document.ParseRequest(many, HWPX))
    long = make(section(para("x" * (MAX_PAGE_CHARS + 1))))
    with pytest.raises(ValueError, match=f"more than {MAX_PAGE_CHARS} characters"):
        await parser.parse(document.ParseRequest(long, HWPX))


async def test_document_parse_reads_hwpx_through_the_runtime() -> None:
    parser = HwpxParser()
    assert HwpxParser.media_types == MEDIA_TYPES
    runtime = Runtime.development(providers=[parser])
    async with runtime.run("hwpx-test") as ctx:
        parsed = await document.parse(ctx, SIMPLE, provider=parser, media_type=HWPX)
        with pytest.raises(ValueError, match="media_type: unsupported type"):
            await document.parse(ctx, SIMPLE, provider=parser, media_type="application/pdf")
    assert [page.text for page in parsed.pages] == ["첫 문단\n둘째 문단", "다음 구역"]


def test_the_pack_exports_its_api() -> None:
    assert set(hwpx.__all__) == {"HwpxParser", "pack", "table", "text"}
