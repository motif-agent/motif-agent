"""The plain text of a DOCX document's body, one line per paragraph or table row."""

from tystio.packs.docx import _walk, body

MODULE = "packs/docx/text.py"


def extract(data: bytes) -> str:
    """One line per paragraph or table row, a tab between cells; only the body is read."""
    return "\n".join(line for block in body.extract(data) for line in _walk.lines(block))


__all__ = ["extract"]
