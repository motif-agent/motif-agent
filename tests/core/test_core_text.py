import pytest

from tystio.agent.kernel.text import TRUNCATION_MARK, shortened


@pytest.mark.parametrize(
    ("text", "limit", "expected"),
    [
        ("", 3, ""),
        ("abc", 3, "abc"),
        ("abcd", 3, "ab…"),
        ("abcdef", 4, "abc…"),
        ("ab", 1, "…"),
    ],
)
def test_text_longer_than_the_limit_ends_in_one_ellipsis(
    text: str, limit: int, expected: str
) -> None:
    assert shortened(text, limit) == expected
    assert len(shortened(text, limit)) <= limit
    assert TRUNCATION_MARK == "…"
