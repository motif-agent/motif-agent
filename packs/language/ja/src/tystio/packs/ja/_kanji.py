import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from tystio.agent.contracts.number import MAX_DIGITS, convert

MYRIAD = 10**4
DIGITS = MappingProxyType(
    {
        **dict.fromkeys("〇零", 0),
        **dict.fromkeys("一壱壹", 1),
        **dict.fromkeys("二弐貳", 2),
        **dict.fromkeys("三参參", 3),
        **dict.fromkeys("四肆", 4),
        **dict.fromkeys("五伍", 5),
        **dict.fromkeys("六陸", 6),
        **dict.fromkeys("七漆柒", 7),
        **dict.fromkeys("八捌", 8),
        **dict.fromkeys("九玖", 9),
    }
)
SMALL_UNITS = MappingProxyType(
    {
        **dict.fromkeys("十拾", 10),
        **dict.fromkeys("百佰陌", 100),
        **dict.fromkeys("千阡仟", 1000),
    }
)
BIG_UNITS = MappingProxyType(
    {**dict.fromkeys("万萬", 10**4), "億": 10**8, "兆": 10**12, "京": 10**16}
)
ARABIC = r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?"
KANJI = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<kanji>[{KANJI}])")
LARGEST_COUNT = 9


class Unreadable(Exception):
    """A problem that ``parse`` reports as a ValueError and ``extract`` skips."""


class Misfit(Unreadable):
    """A number too large for the place left after a unit; ``extract`` skips the whole run."""


@dataclass
class _Reading:
    total: Decimal = Decimal(0)
    section: Decimal = Decimal(0)
    current: Decimal | None = None
    small: int = MYRIAD
    big: int | None = None
    closed: bool = False


type Step = Callable[[_Reading, str, str | None], None]


def _arabic(token: str) -> Decimal:
    value = convert(token)
    if value is None:
        raise Unreadable(f"has more than {MAX_DIGITS} digits")
    return value


def _room(reading: _Reading) -> int | None:
    if reading.small < MYRIAD:
        return reading.small
    return reading.big


def _digit(reading: _Reading, token: str, kind: str | None) -> None:
    if reading.current is not None:
        raise Unreadable("has two numbers in a row")
    value = _arabic(token) if kind == "arabic" else Decimal(DIGITS[token])
    room = _room(reading)
    if room is not None and value >= room:
        raise Misfit(f"has {value:f} where only a number below {room} fits")
    reading.current = value


def _small_unit(reading: _Reading, token: str, kind: str | None) -> None:
    unit = SMALL_UNITS[token]
    count = Decimal(1) if reading.current is None else reading.current
    whole = count == count.to_integral_value()
    if unit >= reading.small or not whole or not 1 <= count <= LARGEST_COUNT:
        raise Unreadable(f"misplaces {token}")
    reading.section += count * unit
    reading.small, reading.current = unit, None


def _big_unit(reading: _Reading, token: str, kind: str | None) -> None:
    unit = BIG_UNITS[token]
    if reading.big is not None and unit >= reading.big:
        raise Unreadable(f"misplaces {token}")
    empty = reading.current is None and reading.section == 0
    if empty and reading.big is not None:
        raise Unreadable(f"misplaces {token}")
    count = reading.section + (Decimal(0) if reading.current is None else reading.current)
    count = Decimal(1) if empty else count
    if count >= MYRIAD:
        raise Misfit(f"has {count:f} where only a number below {MYRIAD} fits")
    reading.total += count * unit
    reading.closed = count != count.to_integral_value()
    reading.section, reading.current = Decimal(0), None
    reading.small, reading.big = MYRIAD, unit


STEPS: MappingProxyType[str, Step] = MappingProxyType(
    {
        **dict.fromkeys(DIGITS, _digit),
        **dict.fromkeys(SMALL_UNITS, _small_unit),
        **dict.fromkeys(BIG_UNITS, _big_unit),
    }
)


def read(text: str) -> Decimal:
    """Big units fall from left to right, each over a count below 10,000; 千 alone is 1,000."""
    reading = _Reading()
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            break
        if reading.closed:
            raise Unreadable(f"misplaces {match.group()}")
        position = match.end()
        token = match.group()
        step = _digit if match.lastgroup == "arabic" else STEPS[token]
        step(reading, token, match.lastgroup)
    if position != len(text) or not text:
        raise Unreadable("is not a Japanese number")
    current = Decimal(0) if reading.current is None else reading.current
    return reading.total + reading.section + current
