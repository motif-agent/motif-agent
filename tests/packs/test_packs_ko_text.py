import unicodedata

import pytest

from motif.agent.blocks.normalize import normalize, normalize_unicode
from motif.agent.sdk.testing import running
from motif.packs.ko import text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("ＡＢＣ１２３", "ABC123"),
        ("한", "한"),
        ("ㄱㄴ 키보드", "ㄱㄴ 키보드"),
        ("ＡㅋＢ", "AㅋB"),
        ("ㅋ", "ㅋ"),
        ("", ""),
    ],
)
def test_korean_normalization_is_nfkc_that_keeps_compatibility_jamo(
    value: str, expected: str
) -> None:
    assert text.normalize(value) == expected


def test_plain_nfkc_would_change_the_jamo() -> None:
    assert normalize_unicode("ㅋ") == unicodedata.normalize("NFKC", "ㅋ") != "ㅋ"


async def test_the_standard_block_runs_the_korean_steps() -> None:
    async with running() as ctx:
        cleaned = await normalize(ctx, "  ＨＥＬＬＯ\x00\t  ㅎㅎ 　 world ", steps=text.STEPS)
    assert cleaned == "HELLO ㅎㅎ world"


def test_only_text_is_normalized() -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/text.py: text: must be a string"):
        text.normalize(None)  # type: ignore[arg-type]
