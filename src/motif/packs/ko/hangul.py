MODULE = "packs/ko/hangul.py"
FIRST_SYLLABLE = 0xAC00
LAST_SYLLABLE = 0xD7A3
VOWEL_COUNT = 21
FINAL_COUNT = 28
INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
VOWELS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
FINALS = "\0ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


def decompose(text: str, *, initials: bool = False) -> str:
    """Split syllables into letters; ``initials=True`` keeps only first consonants (초성)."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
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


def _syllable(initial: str, vowel: str, final: str = "") -> str:
    index = INITIALS.index(initial) * VOWEL_COUNT + VOWELS.index(vowel)
    return chr(FIRST_SYLLABLE + index * FINAL_COUNT + (FINALS.index(final) if final else 0))


def compose(text: str) -> str:
    """Join letters into syllables; a consonant between two vowels starts the next one."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    out: list[str] = []
    position = 0
    while position < len(text):
        initial, vowel = text[position], text[position + 1 : position + 2]
        if initial not in INITIALS or not vowel or vowel not in VOWELS:
            out.append(initial)
            position += 1
            continue
        final = text[position + 2 : position + 3]
        following = text[position + 3 : position + 4]
        if final and final in FINALS[1:] and not (following and following in VOWELS):
            out.append(_syllable(initial, vowel, final))
            position += 3
        else:
            out.append(_syllable(initial, vowel))
            position += 2
    return "".join(out)


__all__ = ["compose", "decompose"]
