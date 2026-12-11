"""Japanese text normalization for the ``normalize`` block."""

import re
import unicodedata
from types import MappingProxyType

from motif.agent.blocks.normalize import STEPS as STANDARD_STEPS
from motif.agent.blocks.normalize import NormalizeStep
from motif.packs.ja._shared.limits import running_text

MODULE = "packs/ja/text.py"
SOUND_MARKS = MappingProxyType({"゛": "゙", "゜": "゚"})
MARKED = re.compile("(.?)([゛゜])", re.DOTALL)
LONE_MARK = re.compile("[゛゜]")


def _joined(match: re.Match[str]) -> str:
    base, mark = match.groups()
    joined = unicodedata.normalize("NFC", unicodedata.normalize("NFKC", base) + SOUND_MARKS[mark])
    return joined if base and len(joined) == 1 else match.group()


def normalize(text: str) -> str:
    """NFKC, but a spacing ゛ or ゜ joins the kana before it (ウ゛ is ヴ) instead of a space."""
    text = running_text(MODULE, "text", text)
    text = MARKED.sub(_joined, text)
    kept = LONE_MARK.findall(text)
    folded = [unicodedata.normalize("NFKC", part) for part in LONE_MARK.split(text)]
    pieces = [folded[0]]
    for mark, rest in zip(kept, folded[1:], strict=True):
        pieces += [mark, rest]
    return "".join(pieces)


STEPS: tuple[NormalizeStep, ...] = (
    normalize,
    STANDARD_STEPS["control"],
    STANDARD_STEPS["whitespace"],
)

__all__ = ["STEPS", "normalize"]
