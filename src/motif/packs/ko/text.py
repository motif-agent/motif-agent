import re
import unicodedata

from motif.agent.blocks.normalize import (
    NormalizeStep,
    collapse_whitespace,
    remove_control_characters,
)

MODULE = "packs/ko/text.py"
COMPATIBILITY_JAMO = re.compile("[\u3130-\u318f]+")


def normalize(text: str) -> str:
    """NFKC that keeps compatibility jamo (U+3130 to U+318F), such as ``ㅋㅋ``."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    kept = COMPATIBILITY_JAMO.findall(text)
    folded = [unicodedata.normalize("NFKC", part) for part in COMPATIBILITY_JAMO.split(text)]
    pieces = [folded[0]]
    for jamo, rest in zip(kept, folded[1:], strict=True):
        pieces += [jamo, rest]
    return "".join(pieces)


STEPS: tuple[NormalizeStep, ...] = (normalize, remove_control_characters, collapse_whitespace)

__all__ = ["STEPS", "normalize"]
