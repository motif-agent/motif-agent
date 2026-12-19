"""Messages are limited in size, elements, attributes and depth; XML must be UTF-8, no DOCTYPE."""

from typing import NoReturn
from xml.etree import ElementTree
from xml.parsers import expat

MODULE = "packs/iso20022/_xml.py"
MAX_BYTES = 16 * 1024 * 1024
MAX_ELEMENTS = 500_000
MAX_ATTRIBUTES = 500_000
MAX_DEPTH = 32


def local(tag: str) -> str:
    return tag.rpartition("}")[2]


def namespace(tag: str) -> str:
    return tag[1:].partition("}")[0] if tag.startswith("{") else ""


def _qualified(name: str) -> str:
    return "{" + name if "}" in name else name


class _Builder:
    def __init__(self) -> None:
        self.tree = ElementTree.TreeBuilder()
        self.elements = 0
        self.attributes = 0
        self.depth = 0

    def start(self, tag: str, attributes: dict[str, str]) -> None:
        self.elements += 1
        self.attributes += len(attributes)
        self.depth += 1
        if self.elements > MAX_ELEMENTS:
            raise ValueError(f"{MODULE}: data: more than {MAX_ELEMENTS} XML elements")
        if self.attributes > MAX_ATTRIBUTES:
            raise ValueError(f"{MODULE}: data: more than {MAX_ATTRIBUTES} XML attributes")
        if self.depth > MAX_DEPTH:
            raise ValueError(f"{MODULE}: data: XML nested more than {MAX_DEPTH} deep")
        named = {_qualified(name): value for name, value in attributes.items()}
        self.tree.start(_qualified(tag), named)

    def end(self, tag: str) -> None:
        self.depth -= 1
        self.tree.end(_qualified(tag))


def _refuse(*_: object) -> NoReturn:
    raise ValueError(f"{MODULE}: data: DOCTYPE and ENTITY declarations are refused")


def _content(data: object) -> bytes:
    if isinstance(data, str):
        data = data.encode("utf-8", "surrogatepass")
    if not isinstance(data, bytes | bytearray) or not data:
        raise ValueError(f"{MODULE}: data: must be non-empty XML bytes or text")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{MODULE}: data: larger than {MAX_BYTES} bytes")
    content = bytes(data)
    try:
        content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{MODULE}: data: XML must be UTF-8") from None
    if b"\0" in content:
        raise ValueError(f"{MODULE}: data: XML must be UTF-8 without NUL characters")
    return content


def read(data: object) -> ElementTree.Element:
    content = _content(data)
    builder = _Builder()
    parser = expat.ParserCreate("UTF-8", "}")
    parser.StartDoctypeDeclHandler = _refuse
    parser.EntityDeclHandler = _refuse
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.tree.data
    try:
        parser.Parse(content, True)
    except expat.ExpatError as error:
        raise ValueError(f"{MODULE}: data: malformed XML ({error})") from None
    return builder.tree.close()
