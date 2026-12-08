"""Korean text for the standard ``normalize`` block.

NFKC turns compatibility jamo, the letters typed alone such as ``ㅋㅋ`` or ``ㄱ``, into the
jamo that join into syllables, which then display and compare differently. ``normalize``
here is NFKC that keeps them: ``normalize(ctx, text, steps=ko.text.STEPS)``.
"""

import re
import unicodedata

from motif.agent.blocks.normalize import (
    NormalizeStep,
    collapse_whitespace,
    remove_control_characters,
)

COMPATIBILITY_JAMO = re.compile("[\u3130-\u318f]+")


def normalize(text: str) -> str:
    """NFKC, leaving compatibility jamo (U+3130 to U+318F) as they are."""
    kept = COMPATIBILITY_JAMO.findall(text)
    folded = [unicodedata.normalize("NFKC", part) for part in COMPATIBILITY_JAMO.split(text)]
    pieces = [folded[0]]
    for jamo, rest in zip(kept, folded[1:], strict=True):
        pieces += [jamo, rest]
    return "".join(pieces)


# The standard steps with Korean Unicode normalization in place of plain NFKC.
STEPS: tuple[NormalizeStep, ...] = (normalize, remove_control_characters, collapse_whitespace)

__all__ = ["STEPS", "normalize"]
