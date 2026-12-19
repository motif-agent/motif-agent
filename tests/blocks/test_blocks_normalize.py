from typing import Any

import pytest

from block_fakes import running
from tystio.agent.blocks.common import MAX_TEXT_CHARS
from tystio.agent.blocks.normalize import DEFAULT_STEPS, STEPS, normalize


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ＡＢＣ１２３", "ABC123"),
        ("ﬁle", "file"),
        ("①", "1"),
        ("한", "한"),
        ("", ""),
    ],
)
def test_the_unicode_step_is_nfkc(text: str, expected: str) -> None:
    assert STEPS["unicode"](text) == expected


def test_the_control_step_keeps_whitespace() -> None:
    assert STEPS["control"]("a\x00b\x07c\td\ne\x7f") == "abc\td\ne"


def test_the_whitespace_step_joins_runs_into_single_spaces() -> None:
    assert STEPS["whitespace"]("  a \t\n b　c  ") == "a b c"


async def test_normalize_block_applies_the_default_steps_in_order() -> None:
    async with running() as ctx:
        assert await normalize(ctx, "  ＨＥＬＬＯ\x00\t  ① 　 world ") == "HELLO 1 world"
        assert await normalize(ctx, "") == ""
    assert DEFAULT_STEPS == (STEPS["unicode"], STEPS["control"], STEPS["whitespace"])


def test_the_steps_are_read_only() -> None:
    with pytest.raises(TypeError):
        STEPS["extra"] = str.strip  # type: ignore[index]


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


async def test_normalize_block_refuses_text_over_the_character_limit() -> None:
    async with running() as ctx:
        assert await normalize(ctx, "x" * MAX_TEXT_CHARS, steps=()) == "x" * MAX_TEXT_CHARS
        with pytest.raises(
            ValueError,
            match=f"^blocks/normalize/block.py: text: must not exceed {MAX_TEXT_CHARS} characters$",
        ):
            await normalize(ctx, "x" * (MAX_TEXT_CHARS + 1))
