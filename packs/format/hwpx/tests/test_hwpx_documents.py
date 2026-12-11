import hashlib
import io
import struct
import tracemalloc
import zipfile

import pytest

from motif.agent.blocks import document
from motif.agent.blocks.document.service import MAX_PAGE_CHARS, MAX_PAGES
from motif.agent.sdk import Runtime
from motif.packs import hwpx
from motif.packs.hwpx import HwpxParser, _archive, _body, table, text
from motif.packs.hwpx import parser as hwpx_parser
from motif.packs.hwpx._shared import archive as bounded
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


def test_tracked_deletions_are_left_out_and_insertions_kept() -> None:
    marked = (
        '<hp:p><hp:run><hp:t>keep<hp:deleteBegin Id="1" TcId="1" paraend="0"/>DELETED'
        '<hp:deleteEnd Id="1" TcId="1" paraend="0"/><hp:insertBegin Id="2" TcId="2"/>INS'
        '<hp:insertEnd Id="2" TcId="2"/></hp:t></hp:run></hp:p>'
    )
    across = (
        '<hp:p><hp:run><hp:t>a<hp:deleteBegin Id="3"/>b<hp:tab/>c</hp:t></hp:run>'
        "<hp:run><hp:t>gone</hp:t></hp:run></hp:p>"
        '<hp:p><hp:run><hp:t>still<hp:deleteEnd Id="3"/>d<hp:tab/>e</hp:t></hp:run></hp:p>'
    )
    outside = (
        '<hp:p><hp:run><hp:t>f</hp:t><hp:deleteBegin Id="4"/><hp:t>no</hp:t>'
        '<hp:deleteBegin Id="5"/><hp:t>no</hp:t><hp:deleteEnd Id="4"/><hp:t>no</hp:t>'
        "<hp:deleteEnd/><hp:t>g</hp:t></hp:run></hp:p>"
    )
    data = make(section(marked, across, outside))
    assert text.extract(data) == "keepINS\na\nd\te\nfg"
    deleted_cell = tabled(
        cell(para("x") + '<hp:p><hp:run><hp:t><hp:deleteBegin Id="6"/>y</hp:t></hp:run></hp:p>')
        + cell('<hp:p><hp:run><hp:t>z<hp:deleteEnd Id="6"/>w</hp:t></hp:run></hp:p>')
    )
    assert table.extract(make(section(deleted_cell))) == ((("x\n", "w"),),)


def test_text_pads_the_columns_a_span_covers_like_table_extract() -> None:
    spanned = tabled(
        cell(para("A"), 0, 0, rows=2) + cell(para("B"), 0, 1),
        cell(para("C"), 1, 1),
        cell(para("D"), 2, 0, cols=2),
    )
    data = make(section(spanned))
    assert table.extract(data) == ((("A", "B"), ("", "C"), ("D", "")),)
    assert text.extract(data) == "A\tB\n\tC\nD\t"


def test_namespace_versions_are_read_by_local_name() -> None:
    data = make(section(para("2016"), paragraph=HP2016))
    assert text.extract(data) == "2016"


def test_tables_in_text_are_tab_separated_rows_with_covered_cells_left_empty() -> None:
    table_paragraph = tabled(
        cell(para("이름"), 0, 0) + cell(para("값"), 0, 1),
        cell(para("합계", "!") + para("둘째 줄"), 1, 0, cols=2),
        before="앞",
        after="뒤",
    )
    only_table = tabled(cell(para("x")))
    data = make(section(para("시작"), table_paragraph, only_table))
    assert text.extract(data) == "시작\n앞\n이름\t값\n합계! 둘째 줄\t\n뒤\nx"


def test_a_table_directly_in_a_paragraph_is_read_too() -> None:
    data = make(section(f"<hp:p>{grid(cell(para('a')) + cell(para('b')))}</hp:p>"))
    assert text.extract(data) == "a\tb"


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


def test_a_nested_table_is_read_once_as_rows_in_its_parent_cell() -> None:
    inner = tabled(cell(para("i1")) + cell(para("i2")))
    data = make(section(tabled(cell(para("outer") + inner)) + tabled(cell(para("next")))))
    assert table.extract(data) == ((("outer\ni1\ti2",),), (("next",),))
    assert text.extract(data) == "outer i1 i2\nnext"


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
        (build({}, mimetype=HWPX + " " * 300), "mimetype: part is larger than 256 bytes"),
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


@pytest.mark.parametrize("declaration", ["<!DOCTYPE sec>", '<!DOCTYPE sec [<!ENTITY e "x">]>'])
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
        text.extract(b"\0" * (bounded.MAX_BYTES + 1))
    large = make(section(para("x" * 5000)))
    monkeypatch.setattr(bounded, "MAX_PART_BYTES", 4096)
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
    monkeypatch.setattr(bounded, "MAX_TOTAL_BYTES", 1000)
    with pytest.raises(ValueError, match="more than 1000 bytes uncompressed"):
        text.extract(make(section(para("x" * 600)), section(para("y" * 600))))
    monkeypatch.setattr(bounded, "MAX_ENTRIES", 2)
    with pytest.raises(ValueError, match="more than 2 archive entries"):
        text.extract(SIMPLE)
    monkeypatch.setattr(bounded, "MAX_ENTRIES", 100)
    monkeypatch.setattr(_archive, "MAX_SECTIONS", 1)
    with pytest.raises(ValueError, match="more than 1 sections"):
        text.extract(SIMPLE)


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
    monkeypatch.setattr(hwpx_parser, "MAX_PAGE_CHARS", 3)
    monkeypatch.setattr(hwpx_parser, "MAX_PAGES", 2)
    assert (await parser.parse(document.ParseRequest(make(section(para("abcdef"))), HWPX))) == {
        "pages": [{"number": 1, "text": "abc"}, {"number": 2, "text": "def"}]
    }
    with pytest.raises(ValueError, match="pages: more than 2, the page limit, of 3 characters"):
        await parser.parse(document.ParseRequest(make(section(para("abcdefg"))), HWPX))


async def test_a_long_section_is_cut_into_pages_at_line_ends() -> None:
    lines = [para("a" * 40_000)] * 3
    long = make(section(*lines), section(para("x" * (MAX_PAGE_CHARS + 1))), section(para("z")))
    parsed = await HwpxParser().probe(document.ParseRequest(long, HWPX))
    assert [page.text for page in parsed.pages] == [
        "a" * 40_000 + "\n" + "a" * 40_000,
        "a" * 40_000,
        "x" * MAX_PAGE_CHARS,
        "x",
        "z",
    ]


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


def single(content: str | bytes, *, compress_type: int = zipfile.ZIP_DEFLATED) -> bytearray:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", HWPX, compress_type=zipfile.ZIP_STORED)
        archive.writestr("Contents/content.hpf", manifest("Contents/section0.xml"))
        archive.writestr("Contents/section0.xml", content, compress_type=compress_type)
    return bytearray(buffer.getvalue())


def test_utf16_without_a_byte_order_mark_cannot_bring_entities_in() -> None:
    bomb = (
        '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><sec><p>&b;</p></sec>'
    )
    with pytest.raises(ValueError, match="section0.xml: XML must be UTF-8 without NUL"):
        text.extract(bytes(single(bomb.encode("utf-16-le"))))
    declared = bomb.replace("UTF-16", "ISO-8859-1").encode("utf-8")
    with pytest.raises(ValueError, match="DOCTYPE and ENTITY declarations are refused"):
        text.extract(bytes(single(declared)))


def test_an_encoding_declaration_does_not_change_utf8_reading() -> None:
    latin = section(para("한글")).replace('encoding="UTF-8"', 'encoding="ISO-8859-1"')
    assert text.extract(bytes(single(latin.encode("utf-8")))) == "한글"


def test_the_element_count_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bounded, "MAX_ELEMENTS", 20)
    with pytest.raises(ValueError, match="section0.xml: more than 20 XML elements"):
        text.extract(make(section(*[para("x")] * 10)))


def test_the_total_size_counts_parts_already_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bounded, "MAX_TOTAL_BYTES", 100)
    with pytest.raises(ValueError, match="archive: more than 100 bytes uncompressed"):
        text.extract(SIMPLE)


def test_a_section_listed_under_several_ids_is_read_once() -> None:
    items = "".join(
        f'<opf:item id="s{index}" href="Contents/section0.xml"/>' for index in range(50)
    )
    hpf = (
        f'<opf:package xmlns:opf="{OPF}"><opf:manifest>{items}'
        '<opf:item id="t" href="section0.xml"/></opf:manifest></opf:package>'
    )
    data = build({"Contents/content.hpf": hpf, "Contents/section0.xml": section(para("once"))})
    assert text.extract(data) == "once"
    assert table.extract(data) == ()


def test_sections_are_sized_before_any_is_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    parsed: list[str] = []
    original = bounded.Archive._parsed

    def counting(self: bounded.Archive, name: str, content: bytes) -> object:
        parsed.append(name)
        return original(self, name, content)

    monkeypatch.setattr(bounded.Archive, "_parsed", counting)
    monkeypatch.setattr(bounded, "MAX_TOTAL_BYTES", 1000)
    with pytest.raises(ValueError, match="more than 1000 bytes uncompressed"):
        text.extract(make(section(para("x" * 300)), section(para("y" * 600))))
    assert parsed == ["Contents/content.hpf"]


def test_sparse_tables_share_a_document_wide_cell_budget() -> None:
    sparse = tabled(cell(para("x"), 315, 315))
    assert table.extract(make(section(*[sparse] * 10)))[9][315][315] == "x"
    with pytest.raises(ValueError, match="^packs/hwpx/table.py: data: tables with more than"):
        table.extract(make(section(*[sparse] * 11)))


def test_the_table_count_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(table, "MAX_TABLES", 2)
    small = tabled(cell(para("x")))
    assert len(table.extract(make(section(small, small)))) == 2
    with pytest.raises(ValueError, match="^packs/hwpx/table.py: data: more than 2 tables"):
        table.extract(make(section(small, small, small)))


def test_an_empty_table_takes_no_cells() -> None:
    assert table.extract(make(section(tabled()))) == ((),)


def corrupt_compressed(compress_type: int) -> bytes:
    data = single(section(para("x" * 3000)), compress_type=compress_type)
    after = data.index(b"</opf:package>")
    start = data.index(b"Contents/section0.xml", after) + len("Contents/section0.xml")
    data[start + 10 : start + 30] = bytes(20)
    return bytes(data)


def patched(data: bytearray, marker: bytes, offset: int, value: bytes) -> bytes:
    at = data.index(marker) + offset
    data[at : at + len(value)] = value
    return bytes(data)


def end_record_offset(data: bytearray) -> bytes:
    at = data.index(b"PK\x05\x06")
    (offset,) = struct.unpack("<I", data[at + 16 : at + 20])
    return patched(data, b"PK\x05\x06", 16, struct.pack("<I", offset + 1000))


def bad_filename() -> bytes:
    data = single(section(para("x")))
    buffer = io.BytesIO(bytes(data))
    with zipfile.ZipFile(buffer, "a") as archive:
        archive.writestr("x\xff.xml", "a")
    grown = bytearray(buffer.getvalue())
    at = grown.index(b"x\xc3\xbf.xml", grown.index(b"PK\x01\x02"))
    grown[at + 1 : at + 3] = b"\xff\xff"
    return bytes(grown)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (corrupt_compressed(zipfile.ZIP_BZIP2), "section0.xml: corrupt part"),
        (corrupt_compressed(zipfile.ZIP_LZMA), "section0.xml: corrupt part"),
        (
            patched(single(section(para("x"))), b"PK\x01\x02", 6, struct.pack("<H", 99)),
            "data: not a ZIP archive",
        ),
        (end_record_offset(single(section(para("x")))), "corrupt part"),
        (bad_filename(), "data: not a ZIP archive"),
    ],
)
def test_every_archive_error_is_a_prefixed_value_error(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/hwpx/_archive.py: .*{message}"):
        text.extract(data)
    with pytest.raises(ValueError, match="^packs/hwpx/_archive.py: "):
        table.extract(data)


@pytest.mark.parametrize(
    "wrapper",
    [
        "<hp:ctrl><hp:header><hp:subList>{}</hp:subList></hp:header></hp:ctrl>",
        "<hp:ctrl><hp:footNote><hp:subList>{}</hp:subList></hp:footNote></hp:ctrl>",
        "<hp:rect><hp:drawText><hp:subList>{}</hp:subList></hp:drawText></hp:rect>",
    ],
)
def test_tables_outside_the_body_are_not_read_as_tables_or_text(wrapper: str) -> None:
    outside = wrapper.format(tabled(cell(para("outside"))))
    paragraph = f"<hp:p><hp:run>{outside}<hp:t>body</hp:t></hp:run></hp:p>"
    data = make(section(paragraph, tabled(cell(para("inside")))))
    assert table.extract(data) == ((("inside",),),)
    assert text.extract(data) == "body\ninside"


END = struct.Struct("<4s4H2LH")
CROWD = 100_000
BOUND = 1024 * 1024


def directory(data: bytes) -> tuple[int, int]:
    at = data.rindex(b"PK\x05\x06")
    _, _, _, _, _, size, offset, _ = END.unpack_from(data, at)
    assert offset + size == at
    return offset, at


def ended(count: int, size: int, offset: int, comment: bytes = b"") -> bytes:
    return END.pack(b"PK\x05\x06", 0, 0, count, count, size, offset, len(comment)) + comment


def wide(count: int, size: int, offset: int) -> bytes:
    record = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, count, count, size, offset)
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, offset + size, 1)
    return record + locator + ended(0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF)


def crowded(*, declared: int | None = None, zip64: bool = False) -> bytes:
    start, at = directory(SIMPLE)
    entries = SIMPLE[start:at] * CROWD
    count = SIMPLE[start:at].count(b"PK\x01\x02") * CROWD
    if zip64:
        return SIMPLE[:start] + entries + wide(count, len(entries), start)
    shown = min(count, 0xFFFF) if declared is None else declared
    return SIMPLE[:start] + entries + ended(shown, len(entries), start)


def unopened(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    opened: list[object] = []
    original = zipfile.ZipFile

    def opening(file: io.BytesIO) -> zipfile.ZipFile:
        opened.append(file)
        return original(file)

    monkeypatch.setattr(zipfile, "ZipFile", opening)
    return opened


def peak(data: bytes) -> int:
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="^packs/hwpx/_archive.py: "):
            text.extract(data)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize(
    "data",
    [crowded(), crowded(declared=1), crowded(zip64=True)],
    ids=["declared", "understated", "zip64"],
)
def test_a_crowded_directory_is_refused_before_the_archive_is_opened(
    data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = unopened(monkeypatch)
    for extract in (text.extract, table.extract):
        with pytest.raises(ValueError, match="_archive.py: data: more than 4096 archive entries"):
            extract(data)
    assert opened == []
    assert peak(data) < BOUND


def test_a_declared_entry_count_over_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    start, at = directory(SIMPLE)
    opened = unopened(monkeypatch)
    with pytest.raises(ValueError, match="data: more than 4096 archive entries"):
        text.extract(SIMPLE[:at] + ended(bounded.MAX_ENTRIES + 1, at - start, start))
    assert opened == []


def test_ordinary_end_records_are_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    start, at = directory(SIMPLE)
    expected = text.extract(SIMPLE)
    count = len(zipfile.ZipFile(io.BytesIO(SIMPLE)).infolist())
    commented = SIMPLE[:at] + ended(count, at - start, start, b"PK\x01\x02" * 5000)
    assert text.extract(commented) == expected
    assert text.extract(bytearray(SIMPLE)) == expected  # type: ignore[arg-type]
    assert text.extract(SIMPLE[:at] + wide(count, at - start, start)) == expected
    monkeypatch.setattr(bounded, "MAX_ENTRIES", count)
    assert text.extract(SIMPLE) == expected
    assert text.extract(SIMPLE[:at] + wide(count, at - start, start)) == expected


@pytest.mark.parametrize(
    "tail", [b"PK\x05\x06", b"PK\x05\x06" + bytes(10), b"PK\x06\x07" + bytes(16)]
)
def test_a_cut_off_end_record_is_not_a_zip_archive(tail: bytes) -> None:
    with pytest.raises(ValueError, match="^packs/hwpx/_archive.py: data: not a ZIP archive"):
        text.extract(b"x" * 100 + tail)
    with pytest.raises(ValueError, match="^packs/hwpx/_archive.py: data: not a ZIP archive"):
        text.extract(tail)


def test_the_attribute_count_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    data = make(section(*[para("x")] * 10))
    assert text.extract(data) == "\n".join("x" * 10)
    monkeypatch.setattr(bounded, "MAX_ATTRIBUTES", 20)
    with pytest.raises(ValueError, match="section0.xml: more than 20 '=' signs, the bound on"):
        text.extract(data)


def test_attributes_are_counted_across_parts_before_any_is_parsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed: list[str] = []
    original = bounded.Archive._parsed

    def counting(self: bounded.Archive, name: str, content: bytes) -> object:
        parsed.append(name)
        return original(self, name, content)

    monkeypatch.setattr(bounded.Archive, "_parsed", counting)
    part = section(para("x"))
    used = manifest("Contents/section0.xml", "Contents/section1.xml").count("=")
    monkeypatch.setattr(bounded, "MAX_ATTRIBUTES", used + part.count("=") * 2 - 1)
    with pytest.raises(ValueError, match="section1.xml: more than [0-9]+ '=' signs"):
        text.extract(make(part, part))
    assert parsed == ["Contents/content.hpf", "Contents/section0.xml"]
    monkeypatch.setattr(bounded, "MAX_ATTRIBUTES", used + part.count("=") * 2)
    assert text.extract(make(part, part)) == "x\nx"


def test_a_part_of_attributes_is_refused_without_being_parsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = "".join(f' a{index:x}=""' for index in range(bounded.MAX_ATTRIBUTES + 1))
    part = f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p{names}/></hs:sec>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", HWPX, compress_type=zipfile.ZIP_STORED)
        archive.writestr("Contents/content.hpf", manifest("Contents/section0.xml"))
        archive.writestr("Contents/section0.xml", part)
    data = buffer.getvalue()
    parsed: list[str] = []
    original = bounded.Archive._parsed

    def counting(self: bounded.Archive, name: str, content: bytes) -> object:
        parsed.append(name)
        return original(self, name, content)

    monkeypatch.setattr(bounded.Archive, "_parsed", counting)
    with pytest.raises(ValueError, match="section0.xml: more than 1000000 '=' signs"):
        text.extract(data)
    assert parsed == ["Contents/content.hpf"]
    assert peak(data) < len(part) * 3


def test_namespaced_and_plain_attributes_are_both_kept() -> None:
    content = (
        f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p id="7" hp:kind="k" other="o">'
        "<hp:run><hp:t>x</hp:t></hp:run></hp:p></hs:sec>"
    )
    (root,) = _archive.sections(make(content))
    assert root[0].attrib == {"id": "7", "{" + HP + "}kind": "k", "other": "o"}


def test_the_entries_of_the_opened_archive_are_counted_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bounded, "_crowded", lambda data: False)
    monkeypatch.setattr(bounded, "MAX_ENTRIES", 2)
    with pytest.raises(ValueError, match="data: more than 2 archive entries"):
        text.extract(SIMPLE)
