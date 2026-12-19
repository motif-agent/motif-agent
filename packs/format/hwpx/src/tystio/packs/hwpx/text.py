"""The plain text of an HWPX document's body, one line per paragraph or table row."""

from tystio.packs.hwpx import _archive, _body

MODULE = "packs/hwpx/text.py"


def extract(data: bytes) -> str:
    """One line per paragraph or table row; no deleted text, text boxes, notes or headers."""
    budget = _body.Budget(MODULE)
    return "\n".join(
        line for section in _archive.sections(data) for line in _body.section_lines(section, budget)
    )


__all__ = ["extract"]
