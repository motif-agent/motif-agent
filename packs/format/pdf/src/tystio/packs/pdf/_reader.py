"""PDFs are opened under hard limits, and any failure inside the reader is a ``ValueError``."""

from collections.abc import Callable
from io import BytesIO

from tystio.agent.blocks.document import MAX_PAGE_CHARS
from tystio.agent.sdk.errors import install_hint

MODULE = "packs/pdf/_reader.py"

try:
    import pypdf
    from pypdf import Configuration, PageObject, PasswordType, PdfReader
    from pypdf.generic import DictionaryObject, PdfObject, StreamObject
except ModuleNotFoundError as error:
    raise ModuleNotFoundError(
        f"{MODULE}: pypdf: package is not installed; {install_hint('pdf')}", name="pypdf"
    ) from error

MAX_BYTES = 32 * 1024 * 1024
MAX_PAGES = 2000
MAX_PASSWORD_CHARS = 1024
MAX_STREAM_BYTES = 8 * 1024 * 1024
MAX_DECODING_WORK = 32 * 1024 * 1024
MAX_DECODED_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 10_000
MAX_DEPTH = 32
MAX_FORMS = 1000
MAX_DETAIL = 200
CONFIGURATION = Configuration(
    maximum_declared_stream_length=MAX_BYTES,
    array_based_stream_maximum_output_length=MAX_STREAM_BYTES,
    jbig2_maximum_output_length=MAX_STREAM_BYTES,
    lzw_maximum_output_length=MAX_STREAM_BYTES,
    run_length_maximum_output_length=MAX_STREAM_BYTES,
    zlib_maximum_output_length=MAX_STREAM_BYTES,
    zlib_maximum_recovery_input_length=MAX_STREAM_BYTES,
    brotli_maximum_output_length=MAX_STREAM_BYTES,
    image_maximum_buffer_size=MAX_STREAM_BYTES,
    stream_decoding_work_maximum_length=MAX_DECODING_WORK,
    xmp_maximum_input_length=MAX_STREAM_BYTES,
    outline_maximum_entries=MAX_ENTRIES,
    outline_maximum_depth=MAX_DEPTH,
    page_tree_maximum_entries=MAX_ENTRIES,
    page_tree_maximum_depth=MAX_DEPTH,
    page_tree_maximum_page_entries=MAX_ENTRIES * MAX_DEPTH,
    form_fields_maximum_entries=MAX_ENTRIES,
    form_fields_maximum_depth=MAX_DEPTH,
    named_destinations_maximum_entries=MAX_ENTRIES,
    named_destinations_maximum_depth=MAX_DEPTH,
    xform_maximum_invocations_per_extraction=MAX_FORMS,
    xfa_decoding_work_maximum_length=MAX_DECODING_WORK,
    jbig2dec_binary=None,
    disable_legacy_handling=True,
)


class PdfRefused(ValueError):
    """A limit or a missing password, kept as it is past the reader's failure handling."""


class Budget:
    """Decoded bytes of content streams, counted across one call."""

    def __init__(self) -> None:
        self.decoded = 0


def _source(data: object) -> bytes:
    if not isinstance(data, bytes | bytearray) or not data:
        raise ValueError(f"{MODULE}: data: must be non-empty bytes")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{MODULE}: data: larger than {MAX_BYTES} bytes")
    return bytes(data)


def require_password(password: object) -> str | None:
    if password is None:
        return None
    if not isinstance(password, str) or len(password) > MAX_PASSWORD_CHARS:
        raise ValueError(f"{MODULE}: password: must be text of at most {MAX_PASSWORD_CHARS}")
    return password


def _unlock(reader: PdfReader, password: str | None) -> None:
    if not reader.is_encrypted:
        return
    if password is None:
        if reader.decrypt("") is PasswordType.NOT_DECRYPTED:
            raise PdfRefused(f"{MODULE}: password: the PDF is encrypted; give its password")
        return
    if reader.decrypt(password) is PasswordType.NOT_DECRYPTED:
        raise PdfRefused(f"{MODULE}: password: does not open the PDF")


def read[T](data: bytes, work: Callable[[PdfReader], T], *, password: str | None = None) -> T:
    """Run ``work`` on the opened PDF; an empty user password needs no ``password``."""
    source, secret = _source(data), require_password(password)
    with pypdf.apply_configuration(CONFIGURATION):
        try:
            reader = PdfReader(BytesIO(source))
            _unlock(reader, secret)
            count = len(reader.pages)
            if not 1 <= count <= MAX_PAGES:
                raise PdfRefused(f"{MODULE}: data: {count} pages, not 1 to {MAX_PAGES}")
            return work(reader)
        except PdfRefused:
            raise
        except Exception as error:  # noqa: BLE001 -- any failure inside the reader means an unreadable PDF
            detail = str(error)[:MAX_DETAIL]
            raise ValueError(
                f"{MODULE}: data: unreadable PDF ({type(error).__name__}: {detail})"
            ) from None


def resolved(value: PdfObject | None) -> PdfObject | None:
    return None if value is None else value.get_object()


def _streams(page: PageObject) -> list[PdfObject | None]:
    contents = resolved(page.get("/Contents"))
    items = list(contents) if isinstance(contents, list) else [contents]
    return [resolved(item) for item in items]


def _forms(resources: PdfObject | None) -> list[PdfObject | None]:
    named = resolved(resources.get("/XObject")) if isinstance(resources, DictionaryObject) else None
    if not isinstance(named, DictionaryObject):
        return []
    found = (named[key] for key in named)
    return [item for item in found if isinstance(item, StreamObject) and _is_form(item)]


def _is_form(stream: StreamObject) -> bool:
    return stream.get("/Subtype") == "/Form"


def _decode(page: PageObject, budget: Budget) -> None:
    """Decode the page's content and form streams up front, so their sizes add up per call."""
    seen: set[int] = set()
    pending = [*_streams(page), *_forms(resolved(page.get("/Resources")))]
    while pending:
        stream = pending.pop()
        if not isinstance(stream, StreamObject) or id(stream) in seen:
            continue
        seen.add(id(stream))
        if len(seen) > MAX_FORMS:
            raise PdfRefused(f"{MODULE}: page: more than {MAX_FORMS} content and form streams")
        budget.decoded += len(stream.get_data())
        if budget.decoded > MAX_DECODED_BYTES:
            raise PdfRefused(f"{MODULE}: data: content decodes to more than {MAX_DECODED_BYTES}")
        pending.extend(_forms(resolved(stream.get("/Resources"))))


def page_text(page: PageObject, number: int, *, layout: bool, budget: Budget) -> str:
    """The page's text; the decoded streams stay cached for the extraction that follows."""
    _decode(page, budget)
    text = page.extract_text(extraction_mode="layout" if layout else "plain")
    if len(text) > MAX_PAGE_CHARS:
        raise PdfRefused(f"{MODULE}: page {number}: more than {MAX_PAGE_CHARS} characters")
    return text
