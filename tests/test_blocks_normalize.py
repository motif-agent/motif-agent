from typing import Any

import pytest

from block_fakes import running
from motif.agent.blocks.normalize import (
    DEFAULT_STEPS,
    collapse_whitespace,
    normalize,
    normalize_unicode,
    remove_control_characters,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ＡＢＣ１２３", "ABC123"),
        ("ﬁle", "file"),
        ("①", "1"),
        ("한", "한"),
        ("ㄱㄴ 키보드", "ㄱㄴ 키보드"),
        ("ＡㅋＢ", "AㅋB"),
        ("ㅋ", "ㅋ"),
        ("", ""),
    ],
)
def test_normalize_unicode_folds_compatibility_forms_but_keeps_jamo(
    text: str, expected: str
) -> None:
    assert normalize_unicode(text) == expected


def test_remove_control_characters_keeps_whitespace() -> None:
    assert remove_control_characters("a\x00b\x07c\td\ne\x7f") == "abc\td\ne"


def test_collapse_whitespace_joins_runs_into_single_spaces() -> None:
    assert collapse_whitespace("  a \t\n b　c  ") == "a b c"


async def test_normalize_block_applies_the_default_steps_in_order() -> None:
    async with running() as ctx:
        assert await normalize(ctx, "  ＨＥＬＬＯ\x00\t  ㅎㅎ 　 world ") == "HELLO ㅎㅎ world"
        assert await normalize(ctx, "") == ""
    assert DEFAULT_STEPS == (normalize_unicode, remove_control_characters, collapse_whitespace)


async def test_normalize_block_runs_custom_steps() -> None:
    applied: list[str] = []

    def shout(text: str) -> str:
        applied.append(text)
        return text.upper()

    async with running() as ctx:
        assert await normalize(ctx, " a b ", steps=(shout, str.strip)) == "A B"
        assert await normalize(ctx, " x ", steps=()) == " x "
    assert applied == [" a b "]


async def test_normalize_block_refuses_non_text_input_and_bad_steps() -> None:
    class Broken:
        def __call__(self, text: str) -> Any:
            return None

    def numbered(text: str) -> Any:
        return 1

    async with running() as ctx:
        with pytest.raises(ValueError, match="text: must be a string"):
            await normalize(ctx, b"bytes")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="step 'numbered' must return a string"):
            await normalize(ctx, "x", steps=(numbered,))
        with pytest.raises(ValueError, match="step 'Broken' must return a string"):
            await normalize(ctx, "x", steps=(Broken(),))
