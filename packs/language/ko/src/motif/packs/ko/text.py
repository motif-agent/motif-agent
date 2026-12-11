"""Korean text normalization for the ``normalize`` block."""

import re
import unicodedata

from motif.agent.blocks.normalize import STEPS as STANDARD_STEPS
from motif.agent.blocks.normalize import NormalizeStep
from motif.packs.ko._shared.limits import running_text

MODULE = "packs/ko/text.py"
COMPATIBILITY_JAMO = re.compile("[\u3130-\u318f]+")


def normalize(text: str) -> str:
    """NFKC that keeps compatibility jamo (U+3130 to U+318F), such as ``ㅋㅋ``."""
    text = running_text(MODULE, "text", text)
    kept = COMPATIBILITY_JAMO.findall(text)
    folded = [unicodedata.normalize("NFKC", part) for part in COMPATIBILITY_JAMO.split(text)]
    pieces = [folded[0]]
    for jamo, rest in zip(kept, folded[1:], strict=True):
        pieces += [jamo, rest]
    return "".join(pieces)


STEPS: tuple[NormalizeStep, ...] = (
    normalize,
    STANDARD_STEPS["control"],
    STANDARD_STEPS["whitespace"],
)

__all__ = ["STEPS", "normalize"]
