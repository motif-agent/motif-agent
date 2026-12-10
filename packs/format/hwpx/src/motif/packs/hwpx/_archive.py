"""Archives, parts and elements are limited; XML must be UTF-8 and a DOCTYPE is refused."""

import lzma
import posixpath
import re
import struct
import zipfile
import zlib
from io import BytesIO
from typing import NoReturn
from xml.etree import ElementTree
from xml.parsers import expat

MODULE = "packs/hwpx/_archive.py"
MIMETYPE = "application/hwp+zip"
MANIFEST = "Contents/content.hpf"
MAX_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 4096
MAX_PART_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_SECTIONS = 1024
MAX_ELEMENTS = 500_000
MAX_ATTRIBUTES = 1_000_000
MAX_COMMENT_BYTES = 65_535
END_RECORD = struct.Struct("<4s4H2LH")
END_SIGNATURE = b"PK\x05\x06"
LOCATOR_SIGNATURE = b"PK\x06\x07"
LOCATOR_BYTES = 20
ENTRY_SIGNATURE = b"PK\x01\x02"
MAX_MIMETYPE_BYTES = 256
SECTION = re.compile(r"(?:^|/)section[0-9]+\.xml$", re.IGNORECASE)
OPEN_ERRORS = (zipfile.BadZipFile, ValueError, NotImplementedError, OSError, EOFError)
ZIP_ERRORS = (*OPEN_ERRORS, zlib.error, lzma.LZMAError, RuntimeError)


def local(tag: str) -> str:
    return tag.rpartition("}")[2]


def _qualified(name: str) -> str:
    return "{" + name if "}" in name else name


def _attributes(given: dict[str, str]) -> dict[str, str]:
    if any("}" in name for name in given):
        return {_qualified(name): value for name, value in given.items()}
    return given


class _Reader:
    def __init__(self, archive: zipfile.ZipFile) -> None:
        self.archive = archive
        self.names = frozenset(archive.namelist())
        self.total = 0
        self.elements = 0
        self.attributes = 0

    def read(self, name: str, *, limit: int | None = None) -> bytes:
        limit = MAX_PART_BYTES if limit is None else limit
        info = self.archive.getinfo(name)
        if info.file_size > limit:
            raise ValueError(f"{MODULE}: {name}: part is larger than {limit} bytes")
        try:
            with self.archive.open(info) as stream:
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
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(f"{MODULE}: {name}: XML must be UTF-8") from None
        if b"\0" in content:
            raise ValueError(f"{MODULE}: {name}: XML must be UTF-8 without NUL characters")
        self.attributes += content.count(b"=")
        if self.attributes > MAX_ATTRIBUTES:
            raise ValueError(
                f"{MODULE}: {name}: more than {MAX_ATTRIBUTES} '=' signs, the bound on attributes"
            )
        return self._parsed(name, content)

    def _parsed(self, name: str, content: bytes) -> ElementTree.Element:
        builder = ElementTree.TreeBuilder()
        parser = expat.ParserCreate("UTF-8", "}")

        def refuse(*_: object) -> NoReturn:
            raise ValueError(f"{MODULE}: {name}: DOCTYPE and ENTITY declarations are refused")

        def start(tag: str, attributes: dict[str, str]) -> None:
            self.elements += 1
            if self.elements > MAX_ELEMENTS:
                raise ValueError(f"{MODULE}: {name}: more than {MAX_ELEMENTS} XML elements")
            builder.start(_qualified(tag), _attributes(attributes))

        parser.StartDoctypeDeclHandler = refuse
        parser.EntityDeclHandler = refuse
        parser.StartElementHandler = start
        parser.EndElementHandler = lambda tag: builder.end(_qualified(tag))
        parser.CharacterDataHandler = builder.data
        try:
            parser.Parse(content, True)
        except expat.ExpatError as error:
            raise ValueError(f"{MODULE}: {name}: malformed XML ({error})") from None
        return builder.close()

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
    names = list(dict.fromkeys(reader.resolve(items[key]) for key in order))
    size = sum(reader.archive.getinfo(name).file_size for name in names)
    if reader.total + size > MAX_TOTAL_BYTES:
        raise ValueError(f"{MODULE}: archive: more than {MAX_TOTAL_BYTES} bytes uncompressed")
    return names


def _end_record(data: bytes) -> int:
    last = len(data) - END_RECORD.size
    if last >= 0 and data.startswith(END_SIGNATURE, last) and data.endswith(b"\0\0"):
        return last
    return data.rfind(END_SIGNATURE, max(last - MAX_COMMENT_BYTES, 0))


def _crowded(data: bytes) -> bool:
    """The entry records of the directory are counted before zipfile builds one object each."""
    at = _end_record(data)
    if at < 0 or at + END_RECORD.size > len(data):
        return False
    _, _, _, _, declared, size, _, _ = END_RECORD.unpack_from(data, at)
    if at >= LOCATOR_BYTES and data.startswith(LOCATOR_SIGNATURE, at - LOCATOR_BYTES):
        return data.count(ENTRY_SIGNATURE, 0, at) > MAX_ENTRIES
    start = max(at - size, 0)
    return declared > MAX_ENTRIES or data.count(ENTRY_SIGNATURE, start, at) > MAX_ENTRIES


def sections(data: bytes) -> tuple[ElementTree.Element, ...]:
    if not isinstance(data, bytes | bytearray) or not data:
        raise ValueError(f"{MODULE}: data: must be non-empty bytes")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{MODULE}: data: larger than {MAX_BYTES} bytes")
    if _crowded(data):
        raise ValueError(f"{MODULE}: data: more than {MAX_ENTRIES} archive entries")
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except OPEN_ERRORS as error:
        raise ValueError(f"{MODULE}: data: not a ZIP archive ({error})") from None
    with archive:
        if len(archive.infolist()) > MAX_ENTRIES:
            raise ValueError(f"{MODULE}: data: more than {MAX_ENTRIES} archive entries")
        reader = _Reader(archive)
        if "mimetype" not in reader.names:
            raise ValueError(f"{MODULE}: mimetype: missing part; not an HWPX document")
        mimetype = (
            reader.read("mimetype", limit=MAX_MIMETYPE_BYTES).decode("ascii", "replace").strip()
        )
        if mimetype != MIMETYPE:
            raise ValueError(f"{MODULE}: mimetype: {mimetype!r} is not {MIMETYPE!r}")
        return tuple(reader.xml(name) for name in _section_names(reader))
