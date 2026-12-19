import io
import itertools
import time
import zipfile

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.hwpx import table, text

FUZZ = settings(max_examples=150, derandomize=True, database=None, deadline=None)
TIME_LIMIT_SECONDS = 5
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
MANIFEST = (
    '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>'
    '<opf:item id="s0" href="Contents/section0.xml"/></opf:manifest></opf:package>'
)
XML_PIECES = st.sampled_from(
    [
        "<hp:p>",
        "</hp:p>",
        "<hp:run>",
        "</hp:run>",
        "<hp:t>",
        "</hp:t>",
        "<hp:tbl>",
        "</hp:tbl>",
        "<hp:tr>",
        "</hp:tr>",
        "<hp:tc>",
        "</hp:tc>",
        "<hp:subList>",
        "</hp:subList>",
        '<hp:cellSpan colSpan="99999" rowSpan="3"/>',
        '<hp:cellAddr colAddr="7" rowAddr="0"/>',
        "<hp:tab/>",
        "글",
        "&amp;",
        "&lt;",
        "&#x41;",
        "&undefined;",
        "<![CDATA[x]]>",
        "<!-- c -->",
        '<!DOCTYPE x [<!ENTITY a "aaaa">]>',
        "<!ENTITY b '&a;&a;'>",
        "&a;",
        "<?pi x?>",
        "\x00",
        "<",
    ]
)
SECTION_BODY = st.lists(XML_PIECES, max_size=25).map("".join)


def archive(section: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as written:
        written.writestr("mimetype", "application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        written.writestr("Contents/content.hpf", MANIFEST, compress_type=zipfile.ZIP_DEFLATED)
        written.writestr("Contents/section0.xml", section, compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def section(body: str) -> str:
    return f'<hs:sec xmlns:hs="urn:s" xmlns:hp="{HP}">{body}</hs:sec>'


def read_or_refuse(data: bytes) -> None:
    started = time.perf_counter()
    for reader in (text.extract, table.extract):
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
@given(SECTION_BODY)
def test_a_section_of_near_valid_xml_is_read_or_refused(body: str) -> None:
    read_or_refuse(archive(section(body)))


@FUZZ
@given(st.data())
def test_an_archive_with_damaged_bytes_is_read_or_refused(data: st.DataObject) -> None:
    content = bytearray(archive(section("<hp:p><hp:run><hp:t>본문</hp:t></hp:run></hp:p>")))
    for _ in range(data.draw(st.integers(min_value=1, max_value=4), label="edits")):
        at = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[at] = data.draw(st.integers(min_value=0, max_value=255), label="byte")
    read_or_refuse(bytes(content))


@pytest.mark.parametrize(
    "declaration",
    [
        '<!DOCTYPE hs:sec [<!ENTITY a "aaaaaaaaaa">'
        + "".join(
            f'<!ENTITY {name} "{f"&{before};" * 10}">'
            for before, name in itertools.pairwise("abcd")
        )
        + "]>",
        '<!DOCTYPE hs:sec [<!ENTITY x SYSTEM "file:///etc/passwd">]>',
        '<!DOCTYPE hs:sec [<!ENTITY % p SYSTEM "http://example.invalid/x.dtd"> %p;]>',
    ],
    ids=["entity-expansion", "external-entity", "parameter-entity"],
)
def test_entity_declarations_are_refused_before_any_expansion(declaration: str) -> None:
    document = declaration + section("<hp:p><hp:run><hp:t>&d;&x;</hp:t></hp:run></hp:p>")
    started = time.perf_counter()
    with pytest.raises(ValueError, match="DOCTYPE and ENTITY declarations are refused"):
        text.extract(archive(document))
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS
