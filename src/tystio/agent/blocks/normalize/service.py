import unicodedata
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

from tystio.agent.sdk.profile import Setting

MODULE = "blocks/normalize/service.py"

type NormalizeStep = Callable[[str], str]

CONTROL_CATEGORY = "Cc"


def normalized_unicode(text: str) -> str:
    """NFKC only; a language whose letters NFKC changes brings its own step."""
    return unicodedata.normalize("NFKC", text)


def without_control_characters(text: str) -> str:
    return "".join(
        character
        for character in text
        if character.isspace() or unicodedata.category(character) != CONTROL_CATEGORY
    )


def collapsed_whitespace(text: str) -> str:
    return " ".join(text.split())


STEPS: Mapping[str, NormalizeStep] = MappingProxyType(
    {
        "unicode": normalized_unicode,
        "control": without_control_characters,
        "whitespace": collapsed_whitespace,
    }
)
DEFAULT_STEPS: tuple[NormalizeStep, ...] = (STEPS["unicode"], STEPS["control"], STEPS["whitespace"])


def require_steps(value: object) -> None:
    if (
        isinstance(value, str)
        or not isinstance(value, Sequence)
        or not all(callable(step) for step in value)
    ):
        raise ValueError(f"{MODULE}: steps: must be a sequence of functions from text to text")


steps: Setting[Sequence[NormalizeStep]] = Setting("normalize.steps", check=require_steps)
