import importlib
from pathlib import Path

import pytest

PACK = Path(__file__).parents[2].name
pages = importlib.import_module(f"motif.packs.{PACK}._shared.pages")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", [""]),
        ("abcd", ["abcd"]),
        ("ab\ncd\nef", ["ab", "cd", "ef"]),
        ("ab\ncdef\ngh", ["ab", "cdef", "gh"]),
        ("abcdefghij", ["abcd", "efgh", "ij"]),
        ("ab\ncdefgh", ["ab", "cdef", "gh"]),
        ("\nabcdef", ["\nabc", "def"]),
        ("abcd\nef", ["abcd", "ef"]),
        ("a\n\n\n\n\nb", ["a\n\n\n", "\nb"]),
    ],
)
def test_text_is_cut_at_the_last_line_end_that_fits_else_at_the_limit(
    text: str, expected: list[str]
) -> None:
    assert list(pages.split(text, 4)) == expected
    assert all(len(piece) <= 4 for piece in expected)


def test_pages_are_numbered_across_texts_up_to_the_page_limit() -> None:
    assert pages.numbered("m", ["abcdef", "", "g"], limit=4, pages=4) == [
        {"number": 1, "text": "abcd"},
        {"number": 2, "text": "ef"},
        {"number": 3, "text": ""},
        {"number": 4, "text": "g"},
    ]
    refused = r"^m: pages: more than 3, the page limit, of 4 characters$"
    with pytest.raises(ValueError, match=refused):
        pages.numbered("m", ["abcdef", "", "g"], limit=4, pages=3)
