import re
import unicodedata
from collections.abc import Callable

type NormalizeStep = Callable[[str], str]

CONTROL_CATEGORY = "Cc"
COMPATIBILITY_JAMO = re.compile("[\u3130-\u318f]+")


def normalize_unicode(text: str) -> str:
    kept = COMPATIBILITY_JAMO.findall(text)
    folded = [unicodedata.normalize("NFKC", part) for part in COMPATIBILITY_JAMO.split(text)]
    pieces = [folded[0]]
    for jamo, rest in zip(kept, folded[1:], strict=True):
        pieces += [jamo, rest]
    return "".join(pieces)


def remove_control_characters(text: str) -> str:
    return "".join(
        character
        for character in text
        if character.isspace() or unicodedata.category(character) != CONTROL_CATEGORY
    )


def collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


DEFAULT_STEPS: tuple[NormalizeStep, ...] = (
    normalize_unicode,
    remove_control_characters,
    collapse_whitespace,
)
