import unicodedata
from collections.abc import Callable

type NormalizeStep = Callable[[str], str]

CONTROL_CATEGORY = "Cc"


def normalize_unicode(text: str) -> str:
    """NFKC. A language whose letters NFKC changes brings its own step, such as
    ``motif.packs.ko.text.normalize``."""
    return unicodedata.normalize("NFKC", text)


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
