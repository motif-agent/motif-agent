import re
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from enum import Enum
from itertools import groupby
from types import MappingProxyType


class Kind(Enum):
    NUMBER = "number"
    DATE = "date"
    TIME = "time"
    DATETIME = "datetime"


# Why: ids 27-36 and 50-58 are dates or times whose form depends on the reader's locale, and
# id 46 is an elapsed time, so those stay numbers unless the workbook writes out their code
BUILT_IN = MappingProxyType(
    {
        14: Kind.DATE,
        15: Kind.DATE,
        16: Kind.DATE,
        17: Kind.DATE,
        18: Kind.TIME,
        19: Kind.TIME,
        20: Kind.TIME,
        21: Kind.TIME,
        22: Kind.DATETIME,
        45: Kind.TIME,
        47: Kind.TIME,
    }
)
TOKEN = re.compile(
    r'"[^"]*"?|\\.|_.|\*.|\[[^\]]*\]?|am/pm|a/p|[ymdhs]|;', re.IGNORECASE | re.DOTALL
)
ELAPSED = re.compile(r"\[(?:h+|m+|s+)\]", re.IGNORECASE)
LETTERS = frozenset("ymdhs")
EPOCH_1904 = datetime(1904, 1, 1)
EPOCH_1900 = datetime(1899, 12, 30)
EPOCH_EARLY = datetime(1899, 12, 31)
LEAP_BUG_SERIAL = 60
LAST_DAY = datetime(9999, 12, 31)
MAX_SERIAL = (LAST_DAY - EPOCH_1900).days + 1
DAY_MILLISECONDS = 86_400_000
PRECISION = 60


def _letters(code: str) -> list[str] | None:
    letters: list[str] = []
    for match in TOKEN.finditer(code):
        token = match[0].lower()
        if token == ";":
            break
        if ELAPSED.fullmatch(token):
            return None
        if token in LETTERS:
            letters.append(token)
    return letters


def kind(code: str) -> Kind:
    """The kind of value a format code shows, from its first section; elapsed times are numbers."""
    letters = _letters(code)
    if letters is None:
        return Kind.NUMBER
    runs = [letter for letter, _ in groupby(letters)]
    minutes = {
        index
        for index, letter in enumerate(runs)
        if letter == "m"
        and ((index > 0 and runs[index - 1] == "h") or runs[index + 1 : index + 2] == ["s"])
    }
    months = {index for index, letter in enumerate(runs) if letter == "m"} - minutes
    has_date = bool(months) or "y" in runs or "d" in runs
    has_time = bool(minutes) or "h" in runs or "s" in runs
    if has_date and has_time:
        return Kind.DATETIME
    if has_date:
        return Kind.DATE
    return Kind.TIME if has_time else Kind.NUMBER


def _epoch(days: int, *, date1904: bool) -> datetime | None:
    if date1904:
        return EPOCH_1904
    if days < 1 or days == LEAP_BUG_SERIAL:
        return None
    # Why: Excel counts a 29 February 1900 that never was, so serials before it are a day off
    return EPOCH_EARLY if days < LEAP_BUG_SERIAL else EPOCH_1900


def converted(serial: Decimal, shown: Kind, *, date1904: bool) -> Decimal | date | datetime | time:
    """A serial as the date, time or datetime it shows; one with no real date stays a number."""
    if shown is Kind.NUMBER or serial < 0 or serial >= MAX_SERIAL:
        return serial
    # Why: a serial is a binary float, so Excel rounds it to the millisecond; finer is noise
    with localcontext(prec=PRECISION):
        milliseconds = int((serial * DAY_MILLISECONDS).to_integral_value(ROUND_HALF_UP))
    days, part = divmod(milliseconds, DAY_MILLISECONDS)
    if shown is Kind.TIME and days == 0:
        return (datetime.min + timedelta(milliseconds=part)).time()
    epoch = _epoch(days, date1904=date1904)
    if epoch is None or (LAST_DAY - epoch).days < days:
        return serial
    moment = epoch + timedelta(days=days, milliseconds=part)
    return moment.date() if shown is Kind.DATE and part == 0 else moment
