import time

from hypothesis import given, settings
from hypothesis import strategies as st

from docx_support import WORD, document, numbering, style, styles
from tystio.packs.docx import body, table, text

FUZZ = settings(max_examples=150, derandomize=True, database=None, deadline=None)
TIME_LIMIT_SECONDS = 5
PIECES = st.sampled_from(
    [
        "<w:p>",
        "</w:p>",
        "<w:pPr>",
        "</w:pPr>",
        '<w:pStyle w:val="H"/>',
        '<w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr>',
        '<w:outlineLvl w:val="99"/>',
        "<w:sectPr/>",
        "<w:r>",
        "</w:r>",
        "<w:t>",
        "</w:t>",
        "<w:tab/>",
        "<w:tbl>",
        "</w:tbl>",
        "<w:tr>",
        "</w:tr>",
        "<w:tc>",
        "</w:tc>",
        '<w:tcPr><w:gridSpan w:val="99999"/></w:tcPr>',
        "<w:tcPr><w:vMerge/></w:tcPr>",
        '<w:trPr><w:gridBefore w:val="7"/></w:trPr>',
        "<w:sdt><w:sdtContent>",
        "</w:sdtContent></w:sdt>",
        "글",
        "&amp;",
        "&undefined;",
        "<![CDATA[x]]>",
        '<!DOCTYPE x [<!ENTITY a "aaaa">]>',
        "\x00",
        "<",
    ]
)
BODY = st.lists(PIECES, max_size=25).map("".join)


def read_or_refuse(data: bytes) -> None:
    started = time.perf_counter()
    for reader in (text.extract, table.extract, body.extract):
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
def test_a_body_of_near_valid_xml_is_read_or_refused(fragment: str) -> None:
    content = f'<w:document xmlns:w="{WORD}"><w:body>{fragment}</w:body></w:document>'
    read_or_refuse(
        document(
            style_part=styles(style("H", "heading 2", based="H", listed="1")),
            numbering_part=numbering({"0": {1: "decimal"}}, {"1": "0"}),
            parts={"word/document.xml": content},
        )
    )


@FUZZ
@given(st.data())
def test_a_document_with_damaged_bytes_is_read_or_refused(data: st.DataObject) -> None:
    content = bytearray(document("<w:p><w:r><w:t>본문</w:t></w:r></w:p>"))
    for _ in range(data.draw(st.integers(min_value=1, max_value=4), label="edits")):
        at = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[at] = data.draw(st.integers(min_value=0, max_value=255), label="byte")
    read_or_refuse(bytes(content))
