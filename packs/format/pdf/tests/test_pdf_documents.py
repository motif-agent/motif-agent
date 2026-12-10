import hashlib
import io
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pypdf import PdfWriter

from motif.agent.blocks import document
from motif.agent.blocks.document.service import MAX_PAGE_CHARS, MAX_PAGES
from motif.agent.sdk import Runtime
from motif.packs import pdf
from motif.packs.pdf import PdfParser, _reader, form, metadata, outline, text
from motif.packs.pdf.form import FieldKind, FormField
from motif.packs.pdf.metadata import Metadata
from motif.packs.pdf.outline import Bookmark
from motif.packs.pdf.parser import MEDIA_TYPES
from motif.packs.pdf.text import PageText

PDF = "application/pdf"
NOT_TEXT: Any = b"secret"
FONT = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"


class Pdf:
    """Hand-written PDF objects with an exact cross-reference table."""

    def __init__(self) -> None:
        self.bodies: list[bytes] = []
        self.font = self.add(FONT)
        self.tree = self.add(b"null")

    def add(self, body: bytes) -> int:
        self.bodies.append(body)
        return len(self.bodies)

    def put(self, number: int, body: bytes) -> None:
        self.bodies[number - 1] = body

    def stream(self, data: bytes, extra: bytes = b"") -> int:
        return self.add(b"<< /Length %d%s >>\nstream\n%s\nendstream" % (len(data), extra, data))

    def flate(self, data: bytes) -> int:
        return self.stream(zlib.compress(data, 9), b" /Filter /FlateDecode")

    def text(self, value: str) -> int:
        escaped = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        return self.stream(b"BT /F1 12 Tf 72 720 Td (%s) Tj ET" % escaped.encode("latin-1"))

    def page(self, content: int | None, resources: bytes = b"") -> int:
        contents = b"" if content is None else b" /Contents %d 0 R" % content
        return self.add(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792]%s"
            b" /Resources << /Font << /F1 %d 0 R >>%s >> >>"
            % (self.tree, contents, self.font, resources)
        )

    def build(self, pages: list[int], *, catalog: bytes = b"", info: bytes | None = None) -> bytes:
        kids = b" ".join(b"%d 0 R" % page for page in pages)
        self.put(self.tree, b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)))
        root = self.add(b"<< /Type /Catalog /Pages %d 0 R%s >>" % (self.tree, catalog))
        extra = b"" if info is None else b" /Info %d 0 R" % self.add(info)
        out = bytearray(b"%PDF-1.7\n")
        offsets = []
        for number, body in enumerate(self.bodies, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        start = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(self.bodies) + 1)
        out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        out += b"trailer\n<< /Size %d /Root %d 0 R%s >>\n" % (len(self.bodies) + 1, root, extra)
        out += b"startxref\n%d\n%%%%EOF\n" % start
        return bytes(out)


def pages(*values: str, info: bytes | None = None) -> bytes:
    built = Pdf()
    return built.build([built.page(built.text(value)) for value in values], info=info)


def encrypted(data: bytes, password: str, algorithm: str = "AES-256") -> bytes:
    writer = PdfWriter(clone_from=io.BytesIO(data))
    writer.encrypt(password, algorithm=algorithm)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


SIMPLE = pages("Hello world", "Second (page)", "Third")


def test_text_is_read_page_by_page_within_a_range() -> None:
    assert text.extract(SIMPLE) == (
        PageText(1, "Hello world"),
        PageText(2, "Second (page)"),
        PageText(3, "Third"),
    )
    assert text.extract(SIMPLE, first=2) == (PageText(2, "Second (page)"), PageText(3, "Third"))
    assert text.extract(SIMPLE, first=2, last=2) == (PageText(2, "Second (page)"),)
    assert text.extract(SIMPLE, last=1, layout=True) == (PageText(1, "Hello world"),)


def test_pages_without_content_or_with_forms_and_images_are_read() -> None:
    built = Pdf()
    image = built.stream(b"\x00", b" /Type /XObject /Subtype /Image /Width 1 /Height 1")
    inner = built.stream(
        b"BT /F1 12 Tf (Inner) Tj ET",
        b" /Type /XObject /Subtype /Form /BBox [0 0 9 9] /Resources << /Font << /F1 %d 0 R >> >>"
        % built.font,
    )
    outer = built.stream(
        b"/Inner Do",
        b" /Type /XObject /Subtype /Form /BBox [0 0 9 9]"
        b" /Resources << /XObject << /Inner %d 0 R /Self 0 0 R >> >>" % inner,
    )
    shown = built.stream(b"/Outer Do /Picture Do")
    listed = built.add(b"[%d 0 R null]" % built.text("Listed"))
    data = built.build(
        [
            built.page(None),
            built.page(shown, b" /XObject << /Outer %d 0 R /Picture %d 0 R >>" % (outer, image)),
            built.page(listed),
        ]
    )
    assert [found.text for found in text.extract(data)] == ["", "Inner\n", "Listed"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"first": 0}, "^packs/pdf/text.py: first: "),
        ({"first": True}, "^packs/pdf/text.py: first: "),
        ({"first": 2, "last": 1}, "^packs/pdf/text.py: last: "),
        ({"last": 4}, "^packs/pdf/text.py: last: the PDF has 3 pages"),
        ({"first": 4}, "^packs/pdf/text.py: first: the PDF has 3 pages"),
        ({"layout": "yes"}, "^packs/pdf/text.py: layout: must be True or False"),
    ],
)
def test_text_refuses_bad_ranges(options: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        text.extract(SIMPLE, **options)


def test_metadata_reads_text_fields_dates_and_page_count() -> None:
    info = (
        b"<< /Title (Report) /Author (Kim) /Subject (Q3) /Keywords (a, b) /Creator (Writer)"
        b" /Producer /NotText /CreationDate (D:20240102030405+09'00') /ModDate (D:2024) >>"
    )
    found = metadata.extract(pages("x", "y", info=info))
    assert (found.title, found.author, found.subject, found.keywords) == (
        "Report",
        "Kim",
        "Q3",
        "a, b",
    )
    assert (found.creator, found.producer, found.pages, found.encrypted) == (
        "Writer",
        None,
        2,
        False,
    )
    assert found.created == datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=9)))
    assert found.modified == datetime(2024, 1, 1)
    assert metadata.extract(SIMPLE) == Metadata(
        None, None, None, None, None, None, None, None, 3, False
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("D:20240102", datetime(2024, 1, 2)),
        ("20240102030405Z", datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)),
        ("D:20240102030405Z00'00'", datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)),
        (
            "D:202401020304-05'30",
            datetime(2024, 1, 2, 3, 4, tzinfo=timezone(-timedelta(hours=5, minutes=30))),
        ),
        ("D:2024010203+01", datetime(2024, 1, 2, 3, tzinfo=timezone(timedelta(hours=1)))),
        (" D:2024 ", datetime(2024, 1, 1)),
        ("D:20241302", None),
        ("D:20240100", None),
        ("D:2024010203+24", None),
        ("yesterday", None),
        ("D:2024" + "0" * 64, None),
        (None, None),
    ],
)
def test_metadata_dates_are_read_strictly(value: str | None, expected: datetime | None) -> None:
    assert metadata._moment(value) == expected


def test_metadata_refuses_overlong_text() -> None:
    info = b"<< /Title (%s) >>" % (b"t" * (metadata.MAX_INFO_CHARS + 1))
    with pytest.raises(ValueError, match=r"^packs/pdf/metadata.py: Title: more than 4096"):
        metadata.extract(pages("x", info=info))


def test_encrypted_pdfs_need_their_password() -> None:
    for algorithm in ("AES-256", "RC4-128"):
        locked = encrypted(SIMPLE, "secret", algorithm)
        with pytest.raises(
            ValueError, match="^packs/pdf/_reader.py: password: the PDF is encrypted"
        ):
            text.extract(locked)
        with pytest.raises(
            ValueError, match="^packs/pdf/_reader.py: password: does not open the PDF"
        ):
            metadata.extract(locked, password="wrong")
        assert text.extract(locked, password="secret", last=1) == (PageText(1, "Hello world"),)
        found = metadata.extract(locked, password="secret")
        assert (found.pages, found.encrypted) == (3, True)


def test_an_empty_user_password_must_still_be_given() -> None:
    locked = encrypted(SIMPLE, "")
    with pytest.raises(ValueError, match="the PDF is encrypted; give its password"):
        outline.extract(locked)
    assert outline.extract(locked, password="") == ()


@pytest.mark.parametrize("password", [b"secret", 7, "x" * (_reader.MAX_PASSWORD_CHARS + 1)])
def test_passwords_must_be_bounded_text(password: Any) -> None:
    with pytest.raises(
        ValueError, match="^packs/pdf/_reader.py: password: must be text of at most"
    ):
        form.extract(SIMPLE, password=password)


def fields(*bodies: bytes) -> bytes:
    built = Pdf()
    page = built.page(built.text("Form"))
    numbers = [built.add(body) for body in bodies]
    listed = b" ".join(b"%d 0 R" % number for number in numbers)
    return built.build([page], catalog=b" /AcroForm << /Fields [%s 99 0 R (loose)] >>" % listed)


def test_form_fields_are_typed_by_kind() -> None:
    data = fields(
        b"<< /T (name) /FT /Tx /V (Kim) >>",
        b"<< /T (blank) /FT /Tx >>",
        b"<< /T (agree) /FT /Btn /V /Yes >>",
        b"<< /T (refuse) /FT /Btn /V /Off >>",
        b"<< /T (unset) /FT /Btn >>",
        b"<< /T (size) /FT /Btn /Ff 32768 /V /Large >>",
        b"<< /T (none) /FT /Btn /Ff 32768 /V /Off >>",
        b"<< /T (push) /FT /Btn /Ff 65536 >>",
        b"<< /T (color) /FT /Ch /Ff 2097152 /V [(red) () (blue) /Bad] >>",
        b"<< /T (city) /FT /Ch /V (Seoul) >>",
        b"<< /T (signed) /FT /Sig /V << /Type /Sig >> >>",
        b"<< /T (unsigned) /FT /Sig >>",
        b"<< /T (odd) /FT /Xx /V (x) >>",
        b"<< /T (bad) /FT (Tx) /V (x) >>",
        b"<< /FT /Tx /V (nameless) >>",
    )
    assert form.extract(data) == (
        FormField("name", FieldKind.TEXT, "Kim"),
        FormField("blank", FieldKind.TEXT, None),
        FormField("agree", FieldKind.CHECKBOX, True),
        FormField("refuse", FieldKind.CHECKBOX, False),
        FormField("unset", FieldKind.CHECKBOX, None),
        FormField("size", FieldKind.RADIO, "Large"),
        FormField("none", FieldKind.RADIO, None),
        FormField("color", FieldKind.CHOICE, ("red", "", "blue")),
        FormField("city", FieldKind.CHOICE, "Seoul"),
        FormField("signed", FieldKind.SIGNATURE, True),
        FormField("unsigned", FieldKind.SIGNATURE, False),
    )


def test_form_fields_inherit_kind_and_value_and_take_dotted_names() -> None:
    built = Pdf()
    page = built.page(built.text("Form"))
    parent = built.add(b"null")
    first = built.add(b"<< /T (first) /Parent %d 0 R /V (Ada) >>" % parent)
    last = built.add(b"<< /T (last) /Parent %d 0 R >>" % parent)
    widget = built.add(b"<< /Subtype /Widget /Parent %d 0 R >>" % parent)
    built.put(
        parent,
        b"<< /T (person) /FT /Tx /V (Default) /Kids [%d 0 R %d 0 R %d 0 R %d 0 R] >>"
        % (first, last, widget, parent),
    )
    single = built.add(b"<< /T (single) /FT /Tx /V (one) /Kids [%d 0 R] >>" % widget)
    data = built.build(
        [page],
        catalog=b" /AcroForm << /Fields [%d 0 R %d 0 R %d 0 R] >>" % (parent, single, parent),
    )
    assert form.extract(data) == (
        FormField("person.first", FieldKind.TEXT, "Ada"),
        FormField("person.last", FieldKind.TEXT, "Default"),
        FormField("single", FieldKind.TEXT, "one"),
    )


def test_documents_without_a_form_have_no_fields() -> None:
    assert form.extract(SIMPLE) == ()
    built = Pdf()
    page = built.page(None)
    assert form.extract(built.build([page], catalog=b" /AcroForm << /Fields 5 >>")) == ()


def test_form_limits_refuse_large_values_names_depths_and_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    big = b"<< /T (big) /FT /Ch /V [(%s) (%s)] >>" % (b"v" * 60_000, b"w" * 60_000)
    with pytest.raises(ValueError, match="^packs/pdf/form.py: big: value of more than 100000"):
        form.extract(fields(big))
    long = b"<< /T (%s) /FT /Tx >>" % (b"n" * (form.MAX_NAME_CHARS + 1))
    with pytest.raises(ValueError, match="^packs/pdf/form.py: field: name of more than 4096"):
        form.extract(fields(long))
    built = Pdf()
    page = built.page(None)
    chain = [built.add(b"null") for _ in range(_reader.MAX_DEPTH + 2)]
    for depth, number in enumerate(chain):
        kids = b"" if depth + 1 == len(chain) else b" /Kids [%d 0 R]" % chain[depth + 1]
        built.put(number, b"<< /T (f) /FT /Tx%s >>" % kids)
    deep = built.build([page], catalog=b" /AcroForm << /Fields [%d 0 R] >>" % chain[0])
    with pytest.raises(ValueError, match="fields nested over 32"):
        form.extract(deep)
    monkeypatch.setattr(_reader, "MAX_ENTRIES", 2)
    with pytest.raises(ValueError, match="^packs/pdf/form.py: data: more than 2 fields"):
        form.extract(fields(*[b"<< /T (f%d) /FT /Tx >>" % index for index in range(3)]))


def test_the_outline_is_flattened_with_levels_and_pages() -> None:
    built = Pdf()
    first = built.page(built.text("One"))
    second = built.page(built.text("Two"))
    top = built.add(b"null")
    chapter = built.add(b"null")
    section = built.add(b"null")
    loose = built.add(b"null")
    nameless = built.add(b"null")
    built.put(top, b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count 3 >>" % (chapter, loose))
    built.put(
        chapter,
        b"<< /Title (Chapter 1) /Parent %d 0 R /Next %d 0 R /Dest [%d 0 R /Fit]"
        b" /First %d 0 R /Last %d 0 R /Count 1 >>" % (top, loose, first, section, section),
    )
    built.put(
        section,
        b"<< /Title (Section 1.1) /Parent %d 0 R /Dest [%d 0 R /XYZ 0 0 0] >>" % (chapter, second),
    )
    built.put(
        loose,
        b"<< /Title (Appendix) /Parent %d 0 R /Prev %d 0 R /Next %d 0 R /Dest [7] >>"
        % (top, chapter, nameless),
    )
    built.put(nameless, b"<< /Parent %d 0 R /Prev %d 0 R >>" % (top, loose))
    data = built.build([first, second], catalog=b" /Outlines %d 0 R" % top)
    assert outline.extract(data) == (
        Bookmark("Chapter 1", 1, 1),
        Bookmark("Section 1.1", 2, 2),
        Bookmark("Appendix", 1, None),
        Bookmark("", 1, None),
    )
    assert outline.extract(SIMPLE) == ()


def test_overlong_bookmark_titles_are_refused() -> None:
    built = Pdf()
    page = built.page(None)
    top = built.add(b"null")
    entry = built.add(
        b"<< /Title (%s) /Parent %d 0 R /Dest [%d 0 R /Fit] >>"
        % (b"t" * (outline.MAX_TITLE_CHARS + 1), top, page)
    )
    built.put(top, b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count 1 >>" % (entry, entry))
    with pytest.raises(ValueError, match="^packs/pdf/outline.py: title: more than 4096"):
        outline.extract(built.build([page], catalog=b" /Outlines %d 0 R" % top))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "^packs/pdf/_reader.py: data: must be non-empty bytes"),
        ("text", "^packs/pdf/_reader.py: data: must be non-empty bytes"),
        (b"hello", r"^packs/pdf/_reader.py: data: unreadable PDF \(PdfStreamError: "),
        (SIMPLE[: len(SIMPLE) // 2], r"unreadable PDF \("),
        (SIMPLE[:-40], r"unreadable PDF \("),
        (SIMPLE.replace(b"/Type /Pages", b"/Type /Nope"), "data: 0 pages, not 1 to 2000"),
        (Pdf().build([]), "^packs/pdf/_reader.py: data: 0 pages, not 1 to 2000"),
    ],
)
def test_malformed_input_fails_closed(data: bytes, message: str) -> None:
    for read in (text.extract, metadata.extract, form.extract, outline.extract):
        with pytest.raises(ValueError, match=message):
            read(data)


def test_size_and_page_count_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_reader, "MAX_BYTES", len(SIMPLE) - 1)
    with pytest.raises(
        ValueError, match=f"^packs/pdf/_reader.py: data: larger than {len(SIMPLE) - 1}"
    ):
        text.extract(SIMPLE)
    monkeypatch.undo()
    monkeypatch.setattr(_reader, "MAX_PAGES", 2)
    with pytest.raises(ValueError, match="^packs/pdf/_reader.py: data: 3 pages, not 1 to 2"):
        metadata.extract(SIMPLE)


def test_a_cyclic_page_tree_fails_closed() -> None:
    built = Pdf()
    page = built.page(None)
    data = built.build([page, built.tree])
    with pytest.raises(ValueError, match=r"unreadable PDF \("):
        text.extract(data)


def test_a_decompression_bomb_stops_at_the_stream_limit() -> None:
    built = Pdf()
    bomb = built.flate(b"BT (" + b"a" * (_reader.MAX_STREAM_BYTES + 1) + b") Tj ET")
    data = built.build([built.page(bomb)])
    assert len(data) < 64 * 1024
    with pytest.raises(ValueError, match=r"unreadable PDF \(LimitReachedError: "):
        text.extract(data)


def test_decoded_content_is_limited_across_pages() -> None:
    built = Pdf()
    filler = built.flate(b" " * (_reader.MAX_STREAM_BYTES - 1))
    count = _reader.MAX_DECODED_BYTES // _reader.MAX_STREAM_BYTES + 1
    data = built.build([built.page(filler) for _ in range(count)])
    assert len(text.extract(data, last=count - 1)) == count - 1
    with pytest.raises(
        ValueError, match="^packs/pdf/_reader.py: data: content decodes to more than"
    ):
        text.extract(data)


def test_form_streams_per_page_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_reader, "MAX_FORMS", 3)
    built = Pdf()
    forms = [built.stream(b"", b" /Subtype /Form /BBox [0 0 1 1]") for _ in range(3)]
    named = b" ".join(b"/X%d %d 0 R" % (index, number) for index, number in enumerate(forms))
    data = built.build([built.page(built.text("x"), b" /XObject << %s >>" % named)])
    with pytest.raises(
        ValueError, match="^packs/pdf/_reader.py: page: more than 3 content and form"
    ):
        text.extract(data)


def test_page_and_total_text_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    long = pages("x" * (MAX_PAGE_CHARS + 1))
    with pytest.raises(
        ValueError, match=f"^packs/pdf/_reader.py: page 1: more than {MAX_PAGE_CHARS}"
    ):
        text.extract(long)
    monkeypatch.setattr(text, "MAX_TEXT_CHARS", 20)
    with pytest.raises(ValueError, match="^packs/pdf/text.py: data: more than 20 characters"):
        text.extract(SIMPLE)


def test_the_parser_is_a_document_parser_provider() -> None:
    parser = PdfParser()
    assert isinstance(parser, document.ParserProvider)
    assert parser.name == "pdf" and PdfParser("other").name == "other"
    assert repr(PdfParser(password="secret")) == "PdfParser(name='pdf')"
    assert PdfParser.media_types == MEDIA_TYPES == frozenset({PDF})
    with pytest.raises(ValueError, match="^packs/pdf/_reader.py: password: must be text"):
        PdfParser(password=NOT_TEXT)
    with pytest.raises(ValueError, match="^packs/pdf/parser.py: name: must be non-empty"):
        PdfParser("")


async def test_the_parser_gives_one_page_per_pdf_page() -> None:
    parsed = await PdfParser().probe(document.ParseRequest(SIMPLE, PDF))
    assert parsed == document.ParsedDocument(
        hashlib.sha256(SIMPLE).hexdigest(),
        (
            document.ParsedPage(1, "Hello world"),
            document.ParsedPage(2, "Second (page)"),
            document.ParsedPage(3, "Third"),
        ),
    )


async def test_the_parser_opens_encrypted_pdfs_with_its_password_and_an_executor() -> None:
    locked = encrypted(SIMPLE, "secret")
    with ThreadPoolExecutor(max_workers=1) as executor:
        parser = PdfParser(password="secret", executor=executor)
        response = await parser.parse(document.ParseRequest(locked, PDF))
    assert [page["text"] for page in response["pages"]] == ["Hello world", "Second (page)", "Third"]
    with pytest.raises(ValueError, match="the PDF is encrypted"):
        await PdfParser().parse(document.ParseRequest(locked, PDF))


async def test_the_parser_refuses_other_media_types_and_page_limits() -> None:
    parser = PdfParser()
    with pytest.raises(
        ValueError, match="^packs/pdf/parser.py: media_type: 'image/png' is not PDF"
    ):
        await parser.parse(document.ParseRequest(SIMPLE, "image/png"))
    many = pages(*["p"] * (MAX_PAGES + 1))
    with pytest.raises(
        ValueError, match=f"^packs/pdf/parser.py: pages: 101 is more than {MAX_PAGES}"
    ):
        await parser.parse(document.ParseRequest(many, PDF))


async def test_document_parse_reads_pdf_through_the_runtime() -> None:
    parser = PdfParser()
    runtime = Runtime.development(providers=[parser])
    async with runtime.run("pdf-test") as ctx:
        parsed = await document.parse(ctx, SIMPLE, provider=parser, media_type=PDF)
    assert [page.text for page in parsed.pages] == ["Hello world", "Second (page)", "Third"]


def test_the_pack_exports_its_api() -> None:
    assert set(pdf.__all__) == {"PdfParser", "form", "metadata", "outline", "pack", "text"}
    assert _reader.CONFIGURATION.jbig2dec_binary is None
