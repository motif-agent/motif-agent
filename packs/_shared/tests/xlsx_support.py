from collections.abc import Mapping
from xml.sax.saxutils import escape, quoteattr

from package_support import RELATIONSHIP, package, relationships

MAIN = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SPREADSHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def cell(
    reference: str | None,
    value: str | None = None,
    *,
    kind: str | None = None,
    style: int | str | None = None,
    formula: str | None = None,
) -> str:
    attributes = "".join(
        f" {name}={quoteattr(str(given))}"
        for name, given in (("r", reference), ("t", kind), ("s", style))
        if given is not None
    )
    inner = "" if formula is None else f"<f>{escape(formula)}</f>"
    inner += "" if value is None else f"<v>{escape(value)}</v>"
    return f"<c{attributes}>{inner}</c>"


def row(number: int | None, *cells: str) -> str:
    attribute = "" if number is None else f' r="{number}"'
    return f"<row{attribute}>{''.join(cells)}</row>"


def worksheet(*rows: str, merged: tuple[str, ...] = (), namespace: str = SPREADSHEET) -> str:
    merges = "".join(f"<mergeCell ref={quoteattr(ref)}/>" for ref in merged)
    tail = f'<mergeCells count="{len(merged)}">{merges}</mergeCells>' if merged else ""
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{namespace}" xmlns:r="{RELATIONSHIP}">'
        f'<dimension ref="A1"/><sheetData>{"".join(rows)}</sheetData>{tail}</worksheet>'
    )


def strings(*items: str) -> str:
    body = "".join(
        item if item.startswith("<si>") else f"<si><t>{escape(item)}</t></si>" for item in items
    )
    return f'<sst xmlns="{SPREADSHEET}" count="{len(items)}">{body}</sst>'


def styles(*formats: int, codes: Mapping[int, str] | None = None) -> str:
    declared = "".join(
        f"<numFmt numFmtId={quoteattr(str(number))} formatCode={quoteattr(code)}/>"
        for number, code in (codes or {}).items()
    )
    cells = "".join(f'<xf numFmtId="{number}" fontId="0"/>' for number in formats)
    return (
        f'<styleSheet xmlns="{SPREADSHEET}"><numFmts>{declared}</numFmts>'
        f'<cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs>{cells}</cellXfs></styleSheet>'
    )


def book(entries: str, properties: str = "") -> str:
    return (
        f'<workbook xmlns="{SPREADSHEET}" xmlns:r="{RELATIONSHIP}">{properties}'
        f"<sheets>{entries}</sheets></workbook>"
    )


def workbook(
    *sheets: str,
    names: tuple[str, ...] | None = None,
    shared: str | None = None,
    style: str | None = None,
    properties: str = "",
    parts: Mapping[str, str | bytes] | None = None,
) -> bytes:
    """A workbook of the given worksheets, named Sheet1, Sheet2, ... unless ``names`` says."""
    titles = names or tuple(f"Sheet{index}" for index in range(1, len(sheets) + 1))
    entries = "".join(
        f'<sheet name={quoteattr(title)} sheetId="{index}" r:id="rId{index}"/>'
        for index, title in enumerate(titles, start=1)
    )
    links = [
        (f"rId{index}", "worksheet", f"worksheets/sheet{index}.xml")
        for index in range(1, len(sheets) + 1)
    ]
    contents: dict[str, str | bytes] = {
        f"xl/worksheets/sheet{index}.xml": body for index, body in enumerate(sheets, start=1)
    }
    if shared is not None:
        links.append(("rIdStrings", "sharedStrings", "sharedStrings.xml"))
        contents["xl/sharedStrings.xml"] = shared
    if style is not None:
        links.append(("rIdStyles", "styles", "/xl/styles.xml"))
        contents["xl/styles.xml"] = style
    contents["xl/workbook.xml"] = book(entries, properties)
    contents["xl/_rels/workbook.xml.rels"] = relationships(*links)
    return package("xl/workbook.xml", MAIN, contents | dict(parts or {}))
