"""Hangul syllables split into letters, and letters joined back into syllables."""

from types import MappingProxyType

from motif.packs.ko._shared.limits import running_text

MODULE = "packs/ko/hangul.py"
FIRST_SYLLABLE = 0xAC00
LAST_SYLLABLE = 0xD7A3
VOWEL_COUNT = 21
FINAL_COUNT = 28
COMPOUND_LENGTH = 2
INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
VOWELS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
FINALS = "\0ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"
VOWEL_SET = frozenset(VOWELS)
FINAL_SET = frozenset(FINALS[1:])
COMPOUND_VOWELS = MappingProxyType(
    {
        "ㅗㅏ": "ㅘ",
        "ㅗㅐ": "ㅙ",
        "ㅗㅣ": "ㅚ",
        "ㅜㅓ": "ㅝ",
        "ㅜㅔ": "ㅞ",
        "ㅜㅣ": "ㅟ",
        "ㅡㅣ": "ㅢ",
    }
)
COMPOUND_FINALS = MappingProxyType(
    {
        "ㄱㅅ": "ㄳ",
        "ㄴㅈ": "ㄵ",
        "ㄴㅎ": "ㄶ",
        "ㄹㄱ": "ㄺ",
        "ㄹㅁ": "ㄻ",
        "ㄹㅂ": "ㄼ",
        "ㄹㅅ": "ㄽ",
        "ㄹㅌ": "ㄾ",
        "ㄹㅍ": "ㄿ",
        "ㄹㅎ": "ㅀ",
        "ㅂㅅ": "ㅄ",
    }
)


def decompose(text: str, *, initials: bool = False) -> str:
    """Split syllables into letters; ``initials=True`` keeps only first consonants (초성)."""
    text = running_text(MODULE, "text", text)
    letters: list[str] = []
    for character in text:
        code = ord(character)
        if not FIRST_SYLLABLE <= code <= LAST_SYLLABLE:
            letters.append(character)
            continue
        index = code - FIRST_SYLLABLE
        initial, rest = divmod(index, VOWEL_COUNT * FINAL_COUNT)
        vowel, final = divmod(rest, FINAL_COUNT)
        letters.append(INITIALS[initial])
        if initials:
            continue
        letters.append(VOWELS[vowel])
        if final:
            letters.append(FINALS[final])
    return "".join(letters)


def _syllable(initial: str, vowel: str, final: str) -> str:
    index = INITIALS.index(initial) * VOWEL_COUNT + VOWELS.index(vowel)
    return chr(FIRST_SYLLABLE + index * FINAL_COUNT + (FINALS.index(final) if final else 0))


def _vowel_at(text: str, position: int) -> tuple[str, int] | None:
    vowel = text[position : position + 1]
    if vowel not in VOWEL_SET:
        return None
    joined = COMPOUND_VOWELS.get(text[position : position + 2])
    return (vowel, position + 1) if joined is None else (joined, position + 2)


def _final_at(text: str, position: int) -> tuple[str, int]:
    final = text[position : position + 1]
    if final not in FINAL_SET:
        return "", position
    after = position + COMPOUND_LENGTH
    joined = COMPOUND_FINALS.get(text[position:after])
    if joined is not None and text[after : after + 1] not in VOWEL_SET:
        return joined, after
    if text[position + 1 : position + 2] in VOWEL_SET:
        return "", position
    return final, position + 1


def compose(text: str) -> str:
    """Join letters into syllables; a consonant before a vowel starts the next syllable."""
    text = running_text(MODULE, "text", text)
    out: list[str] = []
    position = 0
    while position < len(text):
        initial = text[position]
        vowel = _vowel_at(text, position + 1) if initial in INITIALS else None
        if vowel is None:
            out.append(initial)
            position += 1
            continue
        final, position = _final_at(text, vowel[1])
        out.append(_syllable(initial, vowel[0], final))
    return "".join(out)


__all__ = ["compose", "decompose"]
