from collections.abc import Mapping
from xml.sax.saxutils import escape, quoteattr

from package_support import RELATIONSHIP, package, relationships

MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def run(text: str) -> str:
    return f'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(
    *texts: str,
    style: str | None = None,
    listed: tuple[str, int | None] | None = None,
    outline: int | None = None,
    section: bool = False,
) -> str:
    properties = "" if style is None else f"<w:pStyle w:val={quoteattr(style)}/>"
    if listed is not None:
        level = "" if listed[1] is None else f'<w:ilvl w:val="{listed[1]}"/>'
        properties += f'<w:numPr>{level}<w:numId w:val="{listed[0]}"/></w:numPr>'
    if outline is not None:
        properties += f'<w:outlineLvl w:val="{outline}"/>'
    if section:
        properties += '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
    head = f"<w:pPr>{properties}</w:pPr>" if properties else ""
    return f"<w:p>{head}{''.join(run(text) for text in texts)}</w:p>"


def cell(*content: str, span: int | None = None, merge: str | None = None) -> str:
    properties = '<w:tcW w:w="2000" w:type="dxa"/>'
    if span is not None:
        properties += f'<w:gridSpan w:val="{span}"/>'
    if merge is not None:
        properties += "<w:vMerge/>" if merge == "" else f'<w:vMerge w:val="{merge}"/>'
    return f"<w:tc><w:tcPr>{properties}</w:tcPr>{''.join(content) or para()}</w:tc>"


def tablerow(*cells: str, before: int | None = None) -> str:
    head = "" if before is None else f'<w:trPr><w:gridBefore w:val="{before}"/></w:trPr>'
    return f"<w:tr>{head}{''.join(cells)}</w:tr>"


def table(*rows: str) -> str:
    head = '<w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr><w:tblGrid/>'
    return f"<w:tbl>{head}{''.join(rows)}</w:tbl>"


def style(
    identifier: str,
    name: str | None = None,
    *,
    based: str | None = None,
    outline: int | None = None,
    listed: str | None = None,
    kind: str | None = "paragraph",
) -> str:
    kind_attribute = "" if kind is None else f" w:type={quoteattr(kind)}"
    inner = "" if name is None else f"<w:name w:val={quoteattr(name)}/>"
    inner += "" if based is None else f"<w:basedOn w:val={quoteattr(based)}/>"
    properties = "" if outline is None else f'<w:outlineLvl w:val="{outline}"/>'
    properties += "" if listed is None else f'<w:numPr><w:numId w:val="{listed}"/></w:numPr>'
    return (
        f"<w:style{kind_attribute} w:styleId={quoteattr(identifier)}>{inner}"
        f"<w:pPr>{properties}</w:pPr></w:style>"
    )


def styles(*items: str) -> str:
    return f'<w:styles xmlns:w="{WORD}">{"".join(items)}</w:styles>'


def numbering(abstracts: Mapping[str, Mapping[int, str | None]], nums: Mapping[str, str]) -> str:
    """``abstracts`` maps an abstract id to level formats; ``nums`` maps a list id to one."""
    body = "".join(
        f'<w:abstractNum w:abstractNumId="{key}">'
        + "".join(
            f'<w:lvl w:ilvl="{level}">'
            + ("" if shown is None else f'<w:numFmt w:val="{shown}"/>')
            + "</w:lvl>"
            for level, shown in levels.items()
        )
        + "</w:abstractNum>"
        for key, levels in abstracts.items()
    )
    body += "".join(
        f'<w:num w:numId="{key}"><w:abstractNumId w:val="{source}"/></w:num>'
        for key, source in nums.items()
    )
    return f'<w:numbering xmlns:w="{WORD}">{body}</w:numbering>'


def body(*blocks: str) -> str:
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{WORD}" xmlns:r="{RELATIONSHIP}"><w:body>{"".join(blocks)}'
        '<w:sectPr><w:pgSz w:w="11906"/></w:sectPr></w:body></w:document>'
    )


def document(
    *blocks: str,
    style_part: str | None = None,
    numbering_part: str | None = None,
    parts: Mapping[str, str | bytes] | None = None,
) -> bytes:
    links = []
    contents: dict[str, str | bytes] = {"word/document.xml": body(*blocks)}
    if style_part is not None:
        links.append(("rId1", "styles", "styles.xml"))
        contents["word/styles.xml"] = style_part
    if numbering_part is not None:
        links.append(("rId2", "numbering", "numbering.xml"))
        contents["word/numbering.xml"] = numbering_part
    contents["word/_rels/document.xml.rels"] = relationships(*links)
    return package("word/document.xml", MAIN, contents | dict(parts or {}))
