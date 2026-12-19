import pytest

from tystio.packs.ko import hangul

EVERY_SYLLABLE = "".join(chr(code) for code in range(0xAC00, 0xD7A4))


@pytest.mark.parametrize(
    ("text", "letters"),
    [
        ("한글", "ㅎㅏㄴㄱㅡㄹ"),
        ("값", "ㄱㅏㅄ"),
        ("닭고기", "ㄷㅏㄺㄱㅗㄱㅣ"),
        ("뷁", "ㅂㅞㄺ"),
        ("Hello 세상!", "Hello ㅅㅔㅅㅏㅇ!"),
        ("ㅋㅋ", "ㅋㅋ"),
    ],
)
def test_syllables_split_into_letters_and_join_back(text: str, letters: str) -> None:
    assert hangul.decompose(text) == letters
    assert hangul.compose(letters) == text


def test_every_syllable_round_trips_even_when_run_together() -> None:
    assert hangul.compose(hangul.decompose(EVERY_SYLLABLE)) == EVERY_SYLLABLE


def test_initials_keep_the_first_consonant_of_each_syllable() -> None:
    assert hangul.decompose("한글 검색 abc", initials=True) == "ㅎㄱ ㄱㅅ abc"


def test_a_consonant_between_vowels_starts_the_next_syllable() -> None:
    assert hangul.compose("ㄱㅏㄴㅏ") == "가나"
    assert hangul.compose("ㅎㅏㄴ") == "한"
    assert hangul.compose("ㅏㄱ") == "ㅏㄱ"
    assert hangul.compose("ㄱㅏㄸ") == "가ㄸ"


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/hangul.py: text: must be a string"):
        hangul.decompose(3)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/ko/hangul.py: text: must be a string"):
        hangul.compose(None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("letters", "text"),
    [
        ("ㄱㅏㅂㅅ", "값"),
        ("ㄱㅏㅂㅅㅣ", "갑시"),
        ("ㄷㅏㄹㄱ", "닭"),
        ("ㄷㅏㄹㄱㄱㅗㄱㅣ", "닭고기"),
        ("ㅇㅏㄴㅈ", "앉"),
        ("ㄱㅗㅏ", "과"),
        ("ㄱㅗㅏㄴ", "관"),
        ("ㅂㅜㅔㄹㄱ", "뷁"),
        ("ㅇㅡㅣㅅㅏ", "의사"),
        ("ㄱㅏㄹㄸ", "갈ㄸ"),
        ("ㄱㅏㄳ", "갃"),
    ],
)
def test_letters_typed_one_by_one_join_into_compound_vowels_and_finals(
    letters: str, text: str
) -> None:
    assert hangul.compose(letters) == text
