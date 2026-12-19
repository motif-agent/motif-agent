import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType

from tystio.agent.contracts.number import MAX_DIGITS, convert

MYRIAD = 10**4
DIGITS = MappingProxyType(
    {
        **dict.fromkeys("零〇", 0),
        **dict.fromkeys("一壹", 1),
        **dict.fromkeys("二两贰貳兩", 2),
        **dict.fromkeys("三叁參", 3),
        **dict.fromkeys("四肆", 4),
        **dict.fromkeys("五伍", 5),
        **dict.fromkeys("六陆陸", 6),
        **dict.fromkeys("七柒", 7),
        **dict.fromkeys("八捌", 8),
        **dict.fromkeys("九玖", 9),
    }
)
ZEROS = frozenset("零〇")
SMALL_UNITS = MappingProxyType(
    {
        **dict.fromkeys("十拾", 10),
        **dict.fromkeys("百佰", 100),
        **dict.fromkeys("千仟", 1000),
    }
)
BIG_UNITS = MappingProxyType({**dict.fromkeys("万萬", 10**4), **dict.fromkeys("亿億", 10**8)})
ARABIC = r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?"
HANZI = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<hanzi>[{HANZI}])")


class Unreadable(Exception):
    """A problem that ``parse`` reports as a ValueError and ``extract`` skips."""


class Misfit(Unreadable):
    """A number too large for the place left after a unit; ``extract`` skips the whole run."""


def _arabic(token: str) -> Decimal:
    value = convert(token)
    if value is None:
        raise Unreadable(f"has more than {MAX_DIGITS} digits")
    return value


@dataclass
class _Reading:
    total: Decimal = Decimal(0)
    section: Decimal = Decimal(0)
    current: Decimal | None = None
    after_zero: bool = False
    last_small: int = MYRIAD
    last_unit: int | None = None
    scales: list[int] = field(default_factory=list)
    room: Decimal | None = None
    big_step: Decimal = Decimal(1)


type Step = Callable[[_Reading, str, str | None], None]


def _step(count: Decimal) -> Decimal:
    return Decimal(1).scaleb(min(0, int(count.as_tuple().exponent)))


def _fit(value: Decimal, room: Decimal | None) -> None:
    if room is not None and value >= room:
        raise Misfit(f"has {value:f} where only a number below {room.normalize():f} fits")


def _zero(reading: _Reading, token: str, kind: str | None) -> None:
    if reading.current is not None and reading.current != 0:
        raise Unreadable("has two numbers in a row")
    reading.current, reading.after_zero = Decimal(0), reading.last_unit is not None


def _digit(reading: _Reading, token: str, kind: str | None) -> None:
    if reading.current is not None and not (reading.current == 0 and reading.after_zero):
        raise Unreadable("has two numbers in a row")
    reading.current = _arabic(token) if kind == "arabic" else Decimal(DIGITS[token])


def _small_unit(reading: _Reading, token: str, kind: str | None) -> None:
    unit = SMALL_UNITS[token]
    if unit == 10 and reading.current == 0 and reading.after_zero:
        reading.current = None
    implied = reading.current is None and (reading.section == 0 or unit == 10)
    if (
        unit >= reading.last_small
        or reading.current == 0
        or (reading.current is None and not implied)
    ):
        raise Unreadable(f"misplaces {token}")
    count = Decimal(1) if reading.current is None else reading.current
    _fit(count * unit, reading.room)
    reading.section += count * unit
    reading.room = unit * _step(count)
    reading.current, reading.after_zero = None, False
    reading.last_small = reading.last_unit = unit


def _big_unit(reading: _Reading, token: str, kind: str | None) -> None:
    unit = BIG_UNITS[token]
    implied = reading.current is None and reading.last_small == MYRIAD
    reading.section += Decimal(0) if reading.current is None else reading.current
    scales = reading.scales
    if scales and unit == scales[-1]:
        raise Unreadable(f"repeats {token}")
    if scales and unit > scales[-1]:
        if len(scales) > 1 or reading.section:
            raise Unreadable(f"misplaces {token}")
        reading.total *= unit
        scales[-1] *= unit
    elif implied and scales:
        raise Unreadable(f"misplaces {token}")
    else:
        count = Decimal(1) if implied else reading.section
        _fit(count * unit, scales[-1] * reading.big_step if scales else None)
        reading.total += count * unit
        reading.big_step = _step(count)
        scales.append(unit)
    reading.room = scales[-1] * reading.big_step
    reading.section, reading.current, reading.after_zero = Decimal(0), None, False
    reading.last_small, reading.last_unit = MYRIAD, unit


STEPS: MappingProxyType[str, Step] = MappingProxyType(
    {
        **dict.fromkeys(DIGITS, _digit),
        **dict.fromkeys(SMALL_UNITS, _small_unit),
        **dict.fromkeys(BIG_UNITS, _big_unit),
        **dict.fromkeys(ZEROS, _zero),
    }
)


def _trailing_digit(reading: _Reading) -> Decimal | None:
    """一万二 reads as 12000: a lone digit after a unit counts the next smaller unit."""
    current, unit = reading.current, reading.last_unit
    if current is None or reading.after_zero or unit is None or unit <= 10:
        return current
    if current == current.to_integral_value() and 0 < current < 10:
        return current * (unit // 10)
    return current


def read(text: str) -> Decimal:
    reading = _Reading()
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            break
        position = match.end()
        token = match.group()
        step = _digit if match.lastgroup == "arabic" else STEPS[token]
        step(reading, token, match.lastgroup)
    if position != len(text) or not text:
        raise Unreadable("is not a Chinese number")
    current = _trailing_digit(reading)
    if current is not None:
        _fit(current, reading.room)
    return reading.total + reading.section + (Decimal(0) if current is None else current)
