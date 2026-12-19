import re

from tystio.packs._shared import text


def test_one_of_prefers_the_longest_word_and_escapes_markup() -> None:
    pattern = re.compile(text.one_of(["a", "ab", "a.b"]))
    assert pattern.fullmatch("ab") and pattern.fullmatch("a.b")
    assert not pattern.fullmatch("axb")
    found = pattern.match("abc")
    assert found is not None and found.group() == "ab"
