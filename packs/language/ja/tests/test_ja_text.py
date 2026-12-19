import pytest

from tystio.agent.blocks.normalize import STEPS, normalize
from tystio.agent.sdk.testing import running
from tystio.packs.ja import text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("ＡＢＣ１２３", "ABC123"),
        ("ｶﾀｶﾅ", "カタカナ"),
        ("ｶﾞｷﾞｸﾞ", "ガギグ"),
        ("ｺｰﾋｰ", "コーヒー"),
        ("ウ゛ァイオリン", "ヴァイオリン"),
        ("ｶ゛", "ガ"),
        ("は゜ん", "ぱん"),
        ("㍻", "平成"),
        ("a゛", "a゛"),
        ("゛", "゛"),
        ("ア゛゛", "ア゛゛"),
        ("ウ゛゛", "ヴ゛"),
        ("", ""),
    ],
)
def test_japanese_normalization_is_nfkc_that_joins_spacing_sound_marks(
    value: str, expected: str
) -> None:
    assert text.normalize(value) == expected


def test_plain_nfkc_would_put_a_space_before_the_mark() -> None:
    assert STEPS["unicode"]("ウ゛") == "ウ ゙"


async def test_the_standard_block_runs_the_japanese_steps() -> None:
    async with running() as ctx:
        cleaned = await normalize(ctx, "  ＨＥＬＬＯ\x00\t ｶﾀｶﾅ　ウ゛ ", steps=text.STEPS)
    assert cleaned == "HELLO カタカナ ヴ"


def test_only_text_is_normalized() -> None:
    with pytest.raises(ValueError, match=r"^packs/ja/text.py: text: must be a string"):
        text.normalize(None)  # type: ignore[arg-type]
