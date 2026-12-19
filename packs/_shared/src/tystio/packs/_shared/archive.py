"""ZIP archives of XML parts, read with bounds: UTF-8 only, no DOCTYPE, sizes and counts limited."""

import base64
import lzma
import struct
import zipfile
import zlib
from collections.abc import Iterable
from io import BytesIO
from typing import NoReturn, Self
from xml.etree import ElementTree
from xml.parsers import expat

MAX_BYTES = 32 * 1024 * 1024
MAX_BASE64 = (MAX_BYTES + 2) // 3 * 4
MAX_ENTRIES = 4096
MAX_PART_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_ELEMENTS = 500_000
MAX_DEPTH = 256
MAX_ATTRIBUTES = 1_000_000
MAX_COMMENT_BYTES = 65_535
END_RECORD = struct.Struct("<4s4H2LH")
END_SIGNATURE = b"PK\x05\x06"
LOCATOR_SIGNATURE = b"PK\x06\x07"
LOCATOR_BYTES = 20
ENTRY_SIGNATURE = b"PK\x01\x02"
OPEN_ERRORS = (zipfile.BadZipFile, ValueError, NotImplementedError, OSError, EOFError)
ZIP_ERRORS = (*OPEN_ERRORS, zlib.error, lzma.LZMAError, RuntimeError)


def local(tag: str) -> str:
    """The name without its ``{namespace}``."""
    return tag.rpartition("}")[2]


def decoded(module: str, data_base64: object) -> bytes:
    """The bytes of a tool's base64 argument, at most ``MAX_BYTES`` once decoded."""
    if not isinstance(data_base64, str) or len(data_base64) > MAX_BASE64:
        raise ValueError(f"{module}: data_base64: must be base64 text of at most {MAX_BASE64}")
    try:
        data = base64.b64decode(data_base64, validate=True)
    except ValueError:
        raise ValueError(f"{module}: data_base64: not valid base64") from None
    if len(data) > MAX_BYTES:
        raise ValueError(f"{module}: data_base64: larger than {MAX_BYTES} bytes once decoded")
    return data


def _qualified(name: str) -> str:
    return "{" + name if "}" in name else name


def _attributes(given: dict[str, str]) -> dict[str, str]:
    if any("}" in name for name in given):
        return {_qualified(name): value for name, value in given.items()}
    return given


def _end_record(data: bytes | bytearray) -> int:
    last = len(data) - END_RECORD.size
    if last >= 0 and data.startswith(END_SIGNATURE, last) and data.endswith(b"\0\0"):
        return last
    return data.rfind(END_SIGNATURE, max(last - MAX_COMMENT_BYTES, 0))


def _crowded(data: bytes | bytearray) -> bool:
    """The entry records of the directory are counted before zipfile builds one object each."""
    at = _end_record(data)
    if at < 0 or at + END_RECORD.size > len(data):
        return False
    _, _, _, _, declared, size, _, _ = END_RECORD.unpack_from(data, at)
    if at >= LOCATOR_BYTES and data.startswith(LOCATOR_SIGNATURE, at - LOCATOR_BYTES):
        return data.count(ENTRY_SIGNATURE, 0, at) > MAX_ENTRIES
    start = max(at - size, 0)
    return declared > MAX_ENTRIES or data.count(ENTRY_SIGNATURE, start, at) > MAX_ENTRIES


def _opened(module: str, data: object) -> zipfile.ZipFile:
    if not isinstance(data, bytes | bytearray) or not data:
        raise ValueError(f"{module}: data: must be non-empty bytes")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{module}: data: larger than {MAX_BYTES} bytes")
    if _crowded(data):
        raise ValueError(f"{module}: data: more than {MAX_ENTRIES} archive entries")
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except OPEN_ERRORS as error:
        raise ValueError(f"{module}: data: not a ZIP archive ({error})") from None
    names = archive.namelist()
    if len(names) > MAX_ENTRIES:
        archive.close()
        raise ValueError(f"{module}: data: more than {MAX_ENTRIES} archive entries")
    if len(set(names)) != len(names):
        archive.close()
        raise ValueError(f"{module}: data: two archive entries have the same name")
    return archive


class Archive:
    """An open archive; every part read counts toward one uncompressed and one element budget."""

    def __init__(self, module: str, data: object) -> None:
        self.module = module
        self.archive = _opened(module, data)
        self.names = frozenset(self.archive.namelist())
        self.total = 0
        self.elements = 0
        self.attributes = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.archive.close()

    def reserve(self, names: Iterable[str]) -> None:
        """Refuse before parsing when the parts together would pass the uncompressed bound."""
        size = sum(self.archive.getinfo(name).file_size for name in set(names))
        if self.total + size > MAX_TOTAL_BYTES:
            raise ValueError(
                f"{self.module}: archive: more than {MAX_TOTAL_BYTES} bytes uncompressed"
            )

    def read(self, name: str) -> bytes:
        info = self.archive.getinfo(name)
        if info.file_size > MAX_PART_BYTES:
            raise ValueError(f"{self.module}: {name}: part is larger than {MAX_PART_BYTES} bytes")
        try:
            with self.archive.open(info) as stream:
                content = stream.read(MAX_PART_BYTES)
        except ZIP_ERRORS as error:
            raise ValueError(f"{self.module}: {name}: corrupt part ({error})") from None
        self.total += len(content)
        if self.total > MAX_TOTAL_BYTES:
            raise ValueError(
                f"{self.module}: archive: more than {MAX_TOTAL_BYTES} bytes uncompressed"
            )
        return content

    def xml(self, name: str) -> ElementTree.Element:
        content = self.read(name)
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(f"{self.module}: {name}: XML must be UTF-8") from None
        if b"\0" in content:
            raise ValueError(f"{self.module}: {name}: XML must be UTF-8 without NUL characters")
        self.attributes += content.count(b"=")
        if self.attributes > MAX_ATTRIBUTES:
            raise ValueError(
                f"{self.module}: {name}: more than {MAX_ATTRIBUTES} '=' signs, "
                "the bound on attributes"
            )
        return self._parsed(name, content)

    def _parsed(self, name: str, content: bytes) -> ElementTree.Element:
        builder = ElementTree.TreeBuilder()
        parser = expat.ParserCreate("UTF-8", "}")
        depth = 0

        def refuse(*_: object) -> NoReturn:
            raise ValueError(f"{self.module}: {name}: DOCTYPE and ENTITY declarations are refused")

        def start(tag: str, attributes: dict[str, str]) -> None:
            nonlocal depth
            self.elements += 1
            depth += 1
            if self.elements > MAX_ELEMENTS:
                raise ValueError(f"{self.module}: {name}: more than {MAX_ELEMENTS} XML elements")
            if depth > MAX_DEPTH:
                raise ValueError(f"{self.module}: {name}: XML nested deeper than {MAX_DEPTH}")
            builder.start(_qualified(tag), _attributes(attributes))

        def end(tag: str) -> None:
            nonlocal depth
            depth -= 1
            builder.end(_qualified(tag))

        parser.StartDoctypeDeclHandler = refuse
        parser.EntityDeclHandler = refuse
        parser.StartElementHandler = start
        parser.EndElementHandler = end
        parser.CharacterDataHandler = builder.data
        try:
            parser.Parse(content, True)
        except expat.ExpatError as error:
            raise ValueError(f"{self.module}: {name}: malformed XML ({error})") from None
        return builder.close()
