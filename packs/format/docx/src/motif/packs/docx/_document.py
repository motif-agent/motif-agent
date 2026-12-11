"""The parts of a word processing document: its body, paragraph styles and list formats."""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from xml.etree.ElementTree import Element

from motif.packs.docx._shared.archive import Archive, local
from motif.packs.docx._shared.package import Package

MODULE = "packs/docx/_document.py"
MAIN_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
        "application/vnd.ms-word.document.macroEnabled.main+xml",
        "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
    }
)
MAX_STYLE_DEPTH = 16
OUTLINE_LEVELS = 9
BODY_TEXT = 0
HEADING = re.compile(r"heading ([1-9])", re.IGNORECASE)
DIGITS = re.compile(r"[0-9]{1,9}")
UNNUMBERED = frozenset({"bullet", "none"})


@dataclass(frozen=True)
class Style:
    name: str
    based: str | None
    outline: int | None
    numbering: tuple[str, int] | None


@dataclass(frozen=True)
class Document:
    body: Element
    styles: Mapping[str, Style]
    ordered: Mapping[tuple[str, int], bool]


def children(element: Element, name: str) -> Iterator[Element]:
    return (item for item in element if local(item.tag) == name)


def child(element: Element | None, name: str) -> Element | None:
    return None if element is None else next(children(element, name), None)


def attribute(element: Element | None, name: str) -> str | None:
    """An attribute read by its local name, as ``w:`` attributes are namespaced."""
    if element is None:
        return None
    return next((given for key, given in element.attrib.items() if local(key) == name), None)


def value(element: Element | None) -> str | None:
    return attribute(element, "val")


def number(element: Element | None) -> int | None:
    text = value(element)
    return int(text) if text is not None and DIGITS.fullmatch(text) else None


def outline(properties: Element | None) -> int | None:
    """A heading level 1 to 9 for outline levels 0 to 8, ``BODY_TEXT`` for 9, else None."""
    level = number(child(properties, "outlineLvl"))
    if level is None or level > OUTLINE_LEVELS:
        return None
    return BODY_TEXT if level == OUTLINE_LEVELS else level + 1


def list_level(properties: Element | None) -> int | None:
    """The ``ilvl`` a paragraph sets in its own ``numPr``, with or without a ``numId``."""
    return number(child(child(properties, "numPr"), "ilvl"))


def numbering(properties: Element | None) -> tuple[str, int] | None:
    found = child(properties, "numPr")
    identifier = value(child(found, "numId"))
    if found is None or identifier is None:
        return None
    return identifier, number(child(found, "ilvl")) or 0


def _styles(root: Element) -> Mapping[str, Style]:
    found: dict[str, Style] = {}
    for style in children(root, "style"):
        identifier = attribute(style, "styleId")
        kind = attribute(style, "type") or "paragraph"
        if identifier is None or identifier in found or kind != "paragraph":
            continue
        properties = child(style, "pPr")
        found[identifier] = Style(
            value(child(style, "name")) or identifier,
            value(child(style, "basedOn")),
            outline(properties),
            numbering(properties),
        )
    return MappingProxyType(found)


def _ordered(root: Element) -> Mapping[tuple[str, int], bool]:
    formats: dict[str, dict[int, bool]] = {}
    for abstract in children(root, "abstractNum"):
        levels: dict[int, bool] = {}
        for entry in children(abstract, "lvl"):
            index = attribute(entry, "ilvl") or ""
            shown = value(child(entry, "numFmt")) or "decimal"
            if DIGITS.fullmatch(index):
                levels.setdefault(int(index), shown not in UNNUMBERED)
        key = attribute(abstract, "abstractNumId") or ""
        formats.setdefault(key, levels)
    found: dict[tuple[str, int], bool] = {}
    for item in children(root, "num"):
        identifier = attribute(item, "numId") or ""
        source = value(child(item, "abstractNumId")) or ""
        for level, ordered in formats.get(source, {}).items():
            found.setdefault((identifier, level), ordered)
    return MappingProxyType(found)


def read(archive: Archive) -> Document:
    package = Package(archive)
    main = package.main(MAIN_TYPES)
    styles = package.related(main, "styles")
    lists = package.related(main, "numbering")
    archive.reserve(part for part in (main, styles, lists) if part is not None)
    body = child(archive.xml(main), "body")
    if body is None:
        raise ValueError(f"{MODULE}: {main}: the document has no body")
    return Document(
        body,
        MappingProxyType({}) if styles is None else _styles(archive.xml(styles)),
        MappingProxyType({}) if lists is None else _ordered(archive.xml(lists)),
    )


def resolved(document: Document, identifier: str | None) -> list[Style]:
    """The style and the styles it is based on, nearest first, without cycles."""
    chain: list[Style] = []
    seen: set[str] = set()
    while identifier is not None and identifier not in seen and len(chain) < MAX_STYLE_DEPTH:
        seen.add(identifier)
        style = document.styles.get(identifier)
        if style is None:
            break
        chain.append(style)
        identifier = style.based
    return chain


def heading(chain: list[Style]) -> int | None:
    for style in chain:
        if style.outline is not None:
            return style.outline or None
    match = HEADING.fullmatch(chain[0].name) if chain else None
    return int(match[1]) if match else None
