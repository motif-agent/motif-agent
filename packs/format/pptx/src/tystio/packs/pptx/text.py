"""The plain text of a PPTX presentation: titles, text frames and table rows, slide by slide."""

from tystio.packs.pptx import slide
from tystio.packs.pptx.slide import Slide

MODULE = "packs/pptx/text.py"


def lines(found: Slide) -> list[str]:
    """The title, each frame's lines, a line per table row with tabs between cells, the notes."""
    result = [] if found.title is None else [found.title]
    for content in found.content:
        if isinstance(content, str):
            result.append(content)
        else:
            result.extend(
                "\t".join(" ".join(cell.replace("\t", " ").split("\n")) for cell in row)
                for row in content
            )
    if found.notes:
        result.append(found.notes)
    return result


def extract(data: bytes, *, notes: bool = False) -> str:
    """Slides in show order, each from its title down; notes follow each slide when asked for."""
    return "\n".join(line for found in slide.extract(data, notes=notes) for line in lines(found))


__all__ = ["extract"]
