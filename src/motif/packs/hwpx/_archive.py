"""Open an HWPX container safely and give its section XML in manifest order.

An HWPX file (OWPML, KS X 6101) is a ZIP archive: ``mimetype`` holds ``application/hwp+zip``,
``Contents/content.hpf`` is an OPF manifest and ``Contents/sectionN.xml`` hold the body.
Elements are matched by local name, so every OWPML namespace version (2011, 2016, ...) reads
the same. Archives and parts are size-limited and XML with a DOCTYPE is refused, so entity
expansion and decompression bombs fail with ``ValueError`` before they use much memory.
"""

import posixpath
import re
import zipfile
import zlib
from io import BytesIO
from xml.etree import ElementTree

MODULE = "packs/hwpx/_archive.py"
MIMETYPE = "application/hwp+zip"
MANIFEST = "Contents/content.hpf"
MAX_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 4096
MAX_PART_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_SECTIONS = 1024
SECTION = re.compile(r"(?:^|/)section\d+\.xml$", re.IGNORECASE)
FORBIDDEN = ("<!DOCTYPE", "<!ENTITY")
ZIP_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)


def local(tag: str) -> str:
    """The tag without its ``{namespace}``."""
    return tag.rpartition("}")[2]


class _Reader:
    def __init__(self, archive: zipfile.ZipFile) -> None:
        self.archive = archive
        self.names = frozenset(archive.namelist())
        self.total = 0

    def read(self, name: str, limit: int | None = None) -> bytes:
        limit = MAX_PART_BYTES if limit is None else limit
        info = self.archive.getinfo(name)
        if info.file_size > limit:
            raise ValueError(f"{MODULE}: {name}: part is larger than {limit} bytes")
        try:
            with self.archive.open(info) as stream:
                # zipfile stops at file_size and fails the CRC check on a lying header.
                content = stream.read(limit)
        except ZIP_ERRORS as error:
            raise ValueError(f"{MODULE}: {name}: corrupt part ({error})") from None
        self.total += len(content)
        if self.total > MAX_TOTAL_BYTES:
            raise ValueError(f"{MODULE}: archive: more than {MAX_TOTAL_BYTES} bytes uncompressed")
        return content

    def xml(self, name: str) -> ElementTree.Element:
        content = self.read(name)
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(f"{MODULE}: {name}: XML must be UTF-8") from None
        if any(marker in text for marker in FORBIDDEN):
            raise ValueError(f"{MODULE}: {name}: DOCTYPE and ENTITY declarations are refused")
        try:
            return ElementTree.fromstring(content)
        except ElementTree.ParseError as error:
            raise ValueError(f"{MODULE}: {name}: malformed XML ({error})") from None

    def resolve(self, href: str) -> str:
        path = posixpath.normpath(href.lstrip("/"))
        if path.startswith(".."):
            raise ValueError(f"{MODULE}: {MANIFEST}: {href!r} points outside the archive")
        for name in (path, posixpath.join("Contents", path)):
            if name in self.names:
                return name
        raise ValueError(f"{MODULE}: {href}: part listed in the manifest is missing")


def _section_names(reader: _Reader) -> list[str]:
    if MANIFEST not in reader.names:
        raise ValueError(f"{MODULE}: {MANIFEST}: missing part")
    manifest = reader.xml(MANIFEST)
    items: dict[str, str] = {}
    for element in manifest.iter():
        href = element.get("href")
        if local(element.tag) == "item" and href and SECTION.search(href):
            items.setdefault(element.get("id", href), href)
    spine = [
        element.get("idref", "")
        for element in manifest.iter()
        if local(element.tag) == "itemref" and element.get("idref") in items
    ]
    order = dict.fromkeys(spine or items)
    if not order:
        raise ValueError(f"{MODULE}: {MANIFEST}: lists no sections")
    if len(order) > MAX_SECTIONS:
        raise ValueError(f"{MODULE}: {MANIFEST}: more than {MAX_SECTIONS} sections")
    return [reader.resolve(items[key]) for key in order]


def sections(data: bytes) -> tuple[ElementTree.Element, ...]:
    """The section roots of an HWPX document, in the manifest's reading order."""
    if not isinstance(data, bytes | bytearray) or not data:
        raise ValueError(f"{MODULE}: data: must be non-empty bytes")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{MODULE}: data: larger than {MAX_BYTES} bytes")
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError(f"{MODULE}: data: not a ZIP archive") from None
    with archive:
        if len(archive.infolist()) > MAX_ENTRIES:
            raise ValueError(f"{MODULE}: data: more than {MAX_ENTRIES} archive entries")
        reader = _Reader(archive)
        if "mimetype" not in reader.names:
            raise ValueError(f"{MODULE}: mimetype: missing part; not an HWPX document")
        mimetype = reader.read("mimetype", 256).decode("ascii", "replace").strip()
        if mimetype != MIMETYPE:
            raise ValueError(f"{MODULE}: mimetype: {mimetype!r} is not {MIMETYPE!r}")
        return tuple(reader.xml(name) for name in _section_names(reader))
