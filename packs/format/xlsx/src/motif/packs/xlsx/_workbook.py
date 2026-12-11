"""The parts of a workbook: its sheets in order, shared strings, date system and date styles."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from xml.etree.ElementTree import Element

from motif.packs.xlsx._dates import BUILT_IN, Kind, kind
from motif.packs.xlsx._shared.archive import Archive, local
from motif.packs.xlsx._shared.package import Package, relation_id

MODULE = "packs/xlsx/_workbook.py"
MAIN_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml",
        "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
        "application/vnd.ms-excel.template.macroEnabled.main+xml",
    }
)
MAX_SHEETS = 1024
ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
DIGITS = re.compile(r"[0-9]{1,9}")
HEXADECIMAL = 16
TRUE = frozenset({"1", "true"})


@dataclass(frozen=True)
class Listed:
    name: str
    visible: bool
    part: str | None


@dataclass(frozen=True)
class Book:
    sheets: tuple[Listed, ...]
    strings: tuple[str, ...]
    kinds: tuple[Kind, ...]
    date1904: bool


def unescaped(text: str) -> str:
    """Characters XML cannot hold are written as ``_xHHHH_``; this writes them back."""
    return ESCAPE.sub(lambda match: chr(int(match[1], HEXADECIMAL)), text)


def children(element: Element, name: str) -> Iterator[Element]:
    return (child for child in element if local(child.tag) == name)


def child(element: Element, name: str) -> Element | None:
    return next(children(element, name), None)


def rich_text(element: Element) -> str:
    """The text of a string item: its own ``t`` and its runs' ``t``, not phonetic guides."""
    parts: list[str] = []
    for part in element:
        name = local(part.tag)
        if name == "t":
            parts.append(part.text or "")
        elif name == "r":
            parts.extend(item.text or "" for item in children(part, "t"))
    return unescaped("".join(parts))


def _listed(package: Package, main: str, workbook: Element) -> tuple[Listed, ...]:
    targets = {
        relation.id: relation.target
        for relation in package.relations(main)
        if relation.kind == "worksheet"
    }
    found: list[Listed] = []
    for sheets in children(workbook, "sheets"):
        for sheet in children(sheets, "sheet"):
            if len(found) == MAX_SHEETS:
                raise ValueError(f"{MODULE}: {main}: more than {MAX_SHEETS} sheets")
            name = sheet.get("name", "")
            identifier = relation_id(sheet) or ""
            part = targets.get(identifier)
            if identifier in targets and part is None:
                raise ValueError(f"{MODULE}: {main}: sheet {name!r}: its part is missing")
            found.append(Listed(name, sheet.get("state", "visible") == "visible", part))
    if not found:
        raise ValueError(f"{MODULE}: {main}: lists no sheets")
    return tuple(found)


def _number(text: str | None) -> int | None:
    return int(text) if text is not None and DIGITS.fullmatch(text) else None


def _kinds(styles: Element) -> tuple[Kind, ...]:
    codes = {
        _number(item.get("numFmtId")): item.get("formatCode", "")
        for formats in children(styles, "numFmts")
        for item in children(formats, "numFmt")
    }
    found: list[Kind] = []
    for formats in children(styles, "cellXfs"):
        for item in children(formats, "xf"):
            number = _number(item.get("numFmtId"))
            code = codes.get(number)
            found.append(kind(code) if code is not None else BUILT_IN.get(number or 0, Kind.NUMBER))
    return tuple(found)


def read(archive: Archive, name: str | None) -> Book:
    """The workbook, with only the sheet named ``name`` when one is given."""
    package = Package(archive)
    main = package.main(MAIN_TYPES)
    workbook = archive.xml(main)
    sheets = _listed(package, main, workbook)
    if name is not None:
        sheets = tuple(sheet for sheet in sheets if sheet.name == name)
        if not sheets:
            raise ValueError(f"{MODULE}: name: the workbook has no sheet {name!r}")
    strings_part = package.related(main, "sharedStrings")
    styles_part = package.related(main, "styles")
    parts = [strings_part, styles_part, *(sheet.part for sheet in sheets)]
    archive.reserve(part for part in parts if part is not None)
    strings = None if strings_part is None else archive.xml(strings_part)
    styles = None if styles_part is None else archive.xml(styles_part)
    properties = child(workbook, "workbookPr")
    return Book(
        sheets,
        () if strings is None else tuple(rich_text(item) for item in children(strings, "si")),
        () if styles is None else _kinds(styles),
        properties is not None and properties.get("date1904", "").lower() in TRUE,
    )
