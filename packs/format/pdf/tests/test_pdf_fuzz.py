import zlib

from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.pdf import form, metadata, outline, text

FUZZ = settings(max_examples=150, derandomize=True, database=None, deadline=None)
PIECES = st.sampled_from(
    [
        b"BT",
        b"ET",
        b"/F1 12 Tf",
        b"(text)",
        b"Tj",
        b"[(a) -20 (b)] TJ",
        b"<00ff>",
        b"/Form Do",
        b"q",
        b"Q",
        b"1 0 0 1 0 0 cm",
        b"0 -14 Td",
        b"T*",
        b"'",
        b"[[[[[[[[",
        b"<< /A <<",
        b"(unclosed",
        b"\\",
        b"%comment",
        b"\x00",
    ]
)
OBJECTS = (
    b"<< /Type /Catalog /Pages 2 0 R /Outlines 6 0 R /AcroForm << /Fields [8 0 R] >> >>",
    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
    b" /Resources << /Font << /F1 5 0 R >> /XObject << /Form 10 0 R >> >> >>",
    None,
    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    b"<< /Type /Outlines /First 7 0 R /Last 7 0 R /Count 1 >>",
    b"<< /Title (Start) /Parent 6 0 R /Dest [3 0 R /Fit] >>",
    b"<< /T (name) /FT /Tx /V (Kim) /Kids [8 0 R] >>",
    b"<< /Title (Memo) /CreationDate (D:20240102) >>",
    b"<< /Subtype /Form /BBox [0 0 9 9] /Length 13 >>\nstream\nBT (form) Tj ET\nendstream",
)


def document(content: bytes, *, compressed: bool = False) -> bytes:
    stream = zlib.compress(content) if compressed else content
    extra = b" /Filter /FlateDecode" if compressed else b""
    body = b"<< /Length %d%s >>\nstream\n%s\nendstream" % (len(stream), extra, stream)
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, given_body in enumerate(OBJECTS, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body if given_body is None else given_body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(OBJECTS) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 9 0 R >>\n" % (len(OBJECTS) + 1)
    return bytes(out + b"startxref\n%d\n%%%%EOF\n" % start)


def read_or_refuse(data: bytes) -> None:
    for read in (text.extract, metadata.extract, form.extract, outline.extract):
        try:
            read(data)
        except ValueError:
            pass


def test_the_fuzz_seed_is_readable() -> None:
    data = document(b"BT /F1 12 Tf (seed) Tj ET")
    assert [page.text for page in text.extract(data)] == ["seed"]
    assert [field.value for field in form.extract(data)] == []


@FUZZ
@given(st.binary(min_size=1, max_size=300))
def test_arbitrary_bytes_are_read_or_refused_with_a_value_error(data: bytes) -> None:
    read_or_refuse(b"%PDF-1.7\n" + data)


@FUZZ
@given(st.lists(PIECES, max_size=30).map(b" ".join), st.booleans())
def test_near_valid_content_streams_are_read_or_refused(content: bytes, compressed: bool) -> None:
    read_or_refuse(document(content, compressed=compressed))


@FUZZ
@given(st.data())
def test_a_document_with_damaged_bytes_is_read_or_refused(data: st.DataObject) -> None:
    content = bytearray(document(b"BT /F1 12 Tf (body) Tj ET"))
    for _ in range(data.draw(st.integers(min_value=1, max_value=4), label="edits")):
        at = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[at] = data.draw(st.integers(min_value=0, max_value=255), label="byte")
    cut = data.draw(st.integers(min_value=1, max_value=len(content)), label="cut")
    read_or_refuse(bytes(content[:cut]))
