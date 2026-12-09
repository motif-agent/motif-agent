import importlib
import re
from pathlib import Path

PACK = Path(__file__).parents[2].name
text = importlib.import_module(f"motif.packs.{PACK}._shared.text")


def test_one_of_prefers_the_longest_word_and_escapes_markup() -> None:
    pattern = re.compile(text.one_of(["a", "ab", "a.b"]))
    assert pattern.fullmatch("ab") and pattern.fullmatch("a.b")
    assert not pattern.fullmatch("axb")
    found = pattern.match("abc")
    assert found is not None and found.group() == "ab"
