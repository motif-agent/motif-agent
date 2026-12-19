import time

from hypothesis import given, settings
from hypothesis import strategies as st

from pptx_support import NAMESPACES, paragraph, presentation, shape, title
from pptx_support import slide as page
from tystio.packs.pptx import slide, table, text

FUZZ = settings(max_examples=150, derandomize=True, database=None, deadline=None)
TIME_LIMIT_SECONDS = 5
PIECES = st.sampled_from(
    [
        "<p:sp>",
        "</p:sp>",
        "<p:nvSpPr><p:nvPr><p:ph type='title'/></p:nvPr></p:nvSpPr>",
        "<p:txBody>",
        "</p:txBody>",
        "<a:p>",
        "</a:p>",
        "<a:r><a:t>x</a:t></a:r>",
        "<a:br/>",
        "<p:grpSp>",
        "</p:grpSp>",
        "<p:graphicFrame><a:graphic><a:graphicData>",
        "</a:graphicData></a:graphic></p:graphicFrame>",
        "<a:tbl>",
        "</a:tbl>",
        "<a:tr>",
        "</a:tr>",
        "<a:tc>",
        '<a:tc hMerge="1">',
        "</a:tc>",
        "글",
        "&amp;",
        "&undefined;",
        "<![CDATA[x]]>",
        '<!DOCTYPE x [<!ENTITY a "aaaa">]>',
        "\x00",
        "<",
    ]
)
TREE = st.lists(PIECES, max_size=25).map("".join)


def read_or_refuse(data: bytes) -> None:
    started = time.perf_counter()
    for reader in (text.extract, table.extract, slide.extract):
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
@given(TREE)
def test_a_slide_of_near_valid_xml_is_read_or_refused(tree: str) -> None:
    body = f"<p:sld {NAMESPACES}><p:cSld><p:spTree>{tree}</p:spTree></p:cSld></p:sld>"
    read_or_refuse(presentation(body))


@FUZZ
@given(st.data())
def test_a_presentation_with_damaged_bytes_is_read_or_refused(data: st.DataObject) -> None:
    content = bytearray(presentation(page(title("제목"), shape(paragraph("본문")))))
    for _ in range(data.draw(st.integers(min_value=1, max_value=4), label="edits")):
        at = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[at] = data.draw(st.integers(min_value=0, max_value=255), label="byte")
    read_or_refuse(bytes(content))
