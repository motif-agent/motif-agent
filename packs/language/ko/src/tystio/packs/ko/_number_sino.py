import re
from dataclasses import dataclass, replace
from decimal import Decimal
from types import MappingProxyType

from tystio.agent.contracts.number import MAX_DIGITS, convert

DIGITS = MappingProxyType(
    {
        "영": 0,
        "공": 0,
        "일": 1,
        "이": 2,
        "삼": 3,
        "사": 4,
        "오": 5,
        "육": 6,
        "륙": 6,
        "칠": 7,
        "팔": 8,
        "구": 9,
    }
)
SMALL_UNITS = MappingProxyType({"십": 10, "백": 100, "천": 1000})
BIG_UNITS = MappingProxyType({"만": 10**4, "억": 10**8, "조": 10**12, "경": 10**16})
ABOVE_SMALL_UNITS = max(SMALL_UNITS.values()) * 10
ABOVE_BIG_UNITS = max(BIG_UNITS.values()) * ABOVE_SMALL_UNITS
ARABIC = r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?"
SINO = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<sino>[{SINO}])|(?P<space>\s+)")
PIECE = re.compile(rf"(?P<arabic>{ARABIC})|(?P<sino>[{SINO}])")


@dataclass(frozen=True)
class State:
    """Running reading; ``room`` bounds what may follow the last unit, ``None`` when unbounded."""

    total: Decimal = Decimal(0)
    section: Decimal = Decimal(0)
    current: Decimal | None = None
    last_small: int = ABOVE_SMALL_UNITS
    last_big: int = ABOVE_BIG_UNITS
    room: Decimal | None = None
    big_room: Decimal | None = None


class Misfit(str):
    """A refusal for a number too large for the place left after a unit."""

    __slots__ = ()


START_STATE = State()
type Prefixes = list[tuple[re.Match[str], State]]


def _room(unit: int, count: Decimal) -> Decimal:
    return unit * Decimal(1).scaleb(min(0, int(count.as_tuple().exponent)))


def _fits(value: Decimal, room: Decimal | None) -> str | None:
    if room is None or value < room:
        return None
    return Misfit(f"has {value:f} where only a number below {room.normalize():f} fits")


def advance(state: State, kind: str | None, token: str) -> State | str:
    """The state after one more piece, or why the piece cannot follow."""
    if kind == "arabic" or token in DIGITS:
        if state.current is not None:
            return "has two numbers in a row"
        if kind != "arabic":
            value: Decimal | None = Decimal(DIGITS[token])
        else:
            value = convert(token)
        if value is None:
            return f"has a number longer than {MAX_DIGITS} digits"
        return _fits(value, state.room) or replace(state, current=value)
    if token in SMALL_UNITS:
        return _small_unit(state, token)
    return _big_unit(state, token)


def _small_unit(state: State, token: str) -> State | str:
    unit = SMALL_UNITS[token]
    if unit >= state.last_small:
        return f"repeats or reverses {token}"
    count = Decimal(1) if state.current is None else state.current
    return _fits(count * unit, state.room) or replace(
        state,
        section=state.section + count * unit,
        current=None,
        last_small=unit,
        room=_room(unit, count),
    )


def _big_unit(state: State, token: str) -> State | str:
    unit = BIG_UNITS[token]
    if unit >= state.last_big:
        return f"repeats or reverses {token}"
    # Why: a bare big unit counts one (만 is 10000) only at the start; after 억, a bare 만
    # more likely lost its count, so it is refused rather than read as 억 + 만.
    implied = state.current is None and state.last_small == ABOVE_SMALL_UNITS
    if implied and state.total:
        return f"needs a count before {token}"
    count = Decimal(1) if implied else state.section + (state.current or Decimal(0))
    return _fits(count * unit, state.big_room) or State(
        total=state.total + count * unit,
        last_big=unit,
        room=_room(unit, count),
        big_room=_room(unit, count),
    )


def value_of(state: State) -> Decimal:
    """The number read so far."""
    return state.total + state.section + (state.current or Decimal(0))


def read(text: str) -> Decimal | str:
    """The whole text as one number, or why it is not one."""
    state = START_STATE
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            break
        position = match.end()
        if match.lastgroup != "space":
            advanced = advance(state, match.lastgroup, match.group())
            if isinstance(advanced, str):
                return advanced
            state = advanced
    if position != len(text):
        return "is not a Korean number"
    return value_of(state)


def prefixes(text: str, start: int, *, hangul_only: bool) -> tuple[Prefixes, int | None]:
    """Readable prefixes, and the end of a piece too large for its place, which voids the run."""
    found: Prefixes = []
    state = START_STATE
    position = start
    while True:
        piece = PIECE.match(text, position)
        if piece is None and found and text[position : position + 1].isspace():
            piece = PIECE.match(text, position + 1)
        loose = hangul_only and piece is not None and piece.lastgroup == "arabic"
        if piece is None or (loose and piece.start() != position):
            break
        advanced = advance(state, piece.lastgroup, piece.group())
        if isinstance(advanced, Misfit):
            return found, piece.end()
        if isinstance(advanced, str) or loose:
            break
        state = advanced
        found.append((piece, state))
        position = piece.end()
    return found, None
