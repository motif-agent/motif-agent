"""Small stand-ins for language and locale packs, so core tests need no pack."""

import unicodedata
from datetime import date, timedelta
from types import MappingProxyType

from motif.agent.blocks.normalize import (
    NormalizeStep,
    collapse_whitespace,
    remove_control_characters,
)
from motif.agent.blocks.pii import DEFAULT_PATTERNS, Patterns

DAY_WORDS = MappingProxyType({"오늘": 0, "내일": 1, "모레": 2})
NEXT_MONDAY = "다음 주 월요일"


def resolve_day_words(text: str, today: date) -> date | None:
    """Reads 오늘, 내일, 모레 and 다음 주 월요일; anything else is None."""
    word = text.strip()
    if word == NEXT_MONDAY:
        return today + timedelta(days=7 - today.weekday())
    offset = DAY_WORDS.get(word)
    return None if offset is None else today + timedelta(days=offset)


PHONE_PATTERNS: Patterns = MappingProxyType(
    {
        "mobile_phone": (r"(?<!\d)01[016789]-\d{3,4}-\d{4}(?!\d)",),
        "landline_phone": (r"(?<!\d)0[2-6]\d?-\d{3,4}-\d{4}(?!\d)",),
        **DEFAULT_PATTERNS,
    }
)


def fold_width(text: str) -> str:
    """NFKC, so full-width letters become ASCII."""
    return unicodedata.normalize("NFKC", text)


WIDTH_STEPS: tuple[NormalizeStep, ...] = (
    fold_width,
    remove_control_characters,
    collapse_whitespace,
)
