"""Plain text of an HWPX document: ``text.extract(data)``.

Paragraphs are separated by newlines, sections follow the manifest's reading order and an
empty paragraph gives an empty line. A table gives one line per row with its cells separated
by tabs; a merged cell appears once. Text boxes, footnotes, headers, footers and pictures are
not read.
"""

from motif.packs.hwpx import _archive, _body

MODULE = "packs/hwpx/text.py"


def extract(data: bytes) -> str:
    """The text of an HWPX document, one line per paragraph or table row."""
    return "\n".join(
        line for section in _archive.sections(data) for line in _body.section_lines(section)
    )


__all__ = ["extract"]
