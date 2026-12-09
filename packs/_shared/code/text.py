"""Regular expression pieces shared by the language packs."""

import re
from collections.abc import Iterable


def one_of(words: Iterable[str]) -> str:
    """An alternation of the words, longest first, each escaped."""
    return "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
