import unicodedata
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

from motif.agent.sdk.profile import Setting

type NormalizeStep = Callable[[str], str]

CONTROL_CATEGORY = "Cc"


def _normalize_unicode(text: str) -> str:
    """NFKC only; a language whose letters NFKC changes brings its own step."""
    return unicodedata.normalize("NFKC", text)


def _remove_control_characters(text: str) -> str:
    return "".join(
        character
        for character in text
        if character.isspace() or unicodedata.category(character) != CONTROL_CATEGORY
    )


def _collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


STEPS: Mapping[str, NormalizeStep] = MappingProxyType(
    {
        "unicode": _normalize_unicode,
        "control": _remove_control_characters,
        "whitespace": _collapse_whitespace,
    }
)
DEFAULT_STEPS: tuple[NormalizeStep, ...] = (STEPS["unicode"], STEPS["control"], STEPS["whitespace"])


def require_steps(value: Sequence[NormalizeStep]) -> None:
    if isinstance(value, str) or not all(callable(step) for step in value):
        raise ValueError(
            "blocks/normalize/service.py: must be a sequence of functions from text to text"
        )


steps: Setting[Sequence[NormalizeStep]] = Setting("normalize.steps", check=require_steps)
