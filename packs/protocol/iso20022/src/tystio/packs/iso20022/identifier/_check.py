import re
import string
from types import MappingProxyType

MAX_TEXT = 256
SPACES = re.compile(r"\s+")
VALUES = MappingProxyType(
    {letter: str(index) for index, letter in enumerate(string.digits + string.ascii_uppercase)}
)
MODULUS = 97


def compact(module: str, value: object) -> str:
    """Spaces are dropped and letters upper-cased; the text is at most ``MAX_TEXT`` long."""
    if not isinstance(value, str):
        raise ValueError(f"{module}: value: must be a string")
    if len(value) > MAX_TEXT:
        raise ValueError(f"{module}: value: longer than {MAX_TEXT} characters")
    compacted = SPACES.sub("", value)
    # Why: str.upper maps some non-ASCII letters to ASCII ("ß" to "SS"), which would let a
    # foreign character pass the ASCII shape checks
    return compacted.upper() if compacted.isascii() else compacted


def remainder(value: str) -> int:
    """ISO 7064 MOD 97-10 over ASCII letters and digits, letters counting 10 to 35."""
    return int("".join(VALUES[character] for character in value)) % MODULUS
