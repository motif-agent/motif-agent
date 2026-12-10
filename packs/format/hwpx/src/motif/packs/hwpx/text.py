"""The plain text of an HWPX document's body, one line per paragraph or table row."""

from motif.packs.hwpx import _archive, _body

MODULE = "packs/hwpx/text.py"


def extract(data: bytes) -> str:
    """One line per paragraph or table row; text boxes, notes, headers and pictures are not read."""
    return "\n".join(
        line for section in _archive.sections(data) for line in _body.section_lines(section)
    )


__all__ = ["extract"]
