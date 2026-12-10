from collections.abc import Mapping, Sequence
from xml.sax.saxutils import escape, quoteattr

from package_support import RELATIONSHIP, package, relationships

MAIN = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
MEDIA = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
PRESENTATION = "http://schemas.openxmlformats.org/presentationml/2006/main"
DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/main"
NAMESPACES = f'xmlns:p="{PRESENTATION}" xmlns:a="{DRAWING}" xmlns:r="{RELATIONSHIP}"'


def paragraph(*runs: str) -> str:
    body = "".join(
        "<a:br/>" if text == "\n" else f"<a:r><a:rPr/><a:t>{escape(text)}</a:t></a:r>"
        for text in runs
    )
    return f"<a:p><a:pPr/>{body}<a:endParaRPr/></a:p>"


def shape(*paragraphs: str, kind: str | None = None, placeholder: bool = False) -> str:
    if kind is not None:
        mark = f"<p:ph type={quoteattr(kind)}/>"
    else:
        mark = '<p:ph idx="1"/>' if placeholder else ""
    body = f"<p:txBody><a:bodyPr/>{''.join(paragraphs)}</p:txBody>" if paragraphs else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="s"/><p:cNvSpPr/><p:nvPr>{mark}</p:nvPr>'
        f"</p:nvSpPr><p:spPr/>{body}</p:sp>"
    )


def title(text: str) -> str:
    return shape(paragraph(text), kind="title")


def cell(text: str | None = None, **merge: str) -> str:
    attributes = "".join(f" {name}={quoteattr(given)}" for name, given in merge.items())
    body = "" if text is None else f"<a:txBody><a:bodyPr/>{paragraph(text)}</a:txBody>"
    return f"<a:tc{attributes}>{body}<a:tcPr/></a:tc>"


def frame(*rows: Sequence[str]) -> str:
    body = "".join(f'<a:tr h="370840">{"".join(row)}</a:tr>' for row in rows)
    return (
        '<p:graphicFrame><p:nvGraphicFramePr/><p:xfrm/><a:graphic><a:graphicData uri="table">'
        f"<a:tbl><a:tblPr/><a:tblGrid/>{body}</a:tbl></a:graphicData></a:graphic>"
        "</p:graphicFrame>"
    )


def group(*shapes: str) -> str:
    return f"<p:grpSp><p:nvGrpSpPr/><p:grpSpPr/>{''.join(shapes)}</p:grpSp>"


def slide(*shapes: str, show: str | None = None) -> str:
    shown = "" if show is None else f" show={quoteattr(show)}"
    return (
        f"<p:sld {NAMESPACES}{shown}><p:cSld><p:spTree><p:nvGrpSpPr/><p:grpSpPr/>"
        f"{''.join(shapes)}</p:spTree></p:cSld></p:sld>"
    )


def notes(*shapes: str) -> str:
    return (
        f"<p:notes {NAMESPACES}><p:cSld><p:spTree>{''.join(shapes)}</p:spTree></p:cSld></p:notes>"
    )


def presentation(
    *slides: str,
    notes_parts: Mapping[int, str] | None = None,
    parts: Mapping[str, str | bytes] | None = None,
) -> bytes:
    """Slides 1, 2, ... in order; ``notes_parts`` gives the notes of a slide by its number."""
    entries = "".join(
        f'<p:sldId id="{255 + index}" r:id="rId{index}"/>' for index in range(1, len(slides) + 1)
    )
    contents: dict[str, str | bytes] = {
        "ppt/presentation.xml": (
            f"<p:presentation {NAMESPACES}><p:sldMasterIdLst/><p:sldIdLst>{entries}</p:sldIdLst>"
            '<p:sldSz cx="9144000" cy="6858000"/></p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": relationships(
            *[
                (f"rId{index}", "slide", f"slides/slide{index}.xml")
                for index in range(1, len(slides) + 1)
            ],
            ("rIdMaster", "slideMaster", "slideMasters/slideMaster1.xml"),
        ),
    }
    for index, body in enumerate(slides, start=1):
        contents[f"ppt/slides/slide{index}.xml"] = body
        links = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")]
        if notes_parts and index in notes_parts:
            links.append(("rId2", "notesSlide", f"../notesSlides/notesSlide{index}.xml"))
            contents[f"ppt/notesSlides/notesSlide{index}.xml"] = notes_parts[index]
        contents[f"ppt/slides/_rels/slide{index}.xml.rels"] = relationships(*links)
    return package("ppt/presentation.xml", MAIN, contents | dict(parts or {}))
