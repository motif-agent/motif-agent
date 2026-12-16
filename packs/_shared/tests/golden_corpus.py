"""Golden corpora for heuristic text rules: each line pins what a reader returns today."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import pytest

from motif.agent.contracts import ParsedNumber, ParsedQuantity

KNOWN_WRONG = "[known_wrong]"
NOTHING = "-"
REFUSED = "!"
INEXACT = "~"
SEPARATOR = "; "
CURRENT_COLUMNS = 2
KNOWN_WRONG_COLUMNS = 3


@dataclass(frozen=True)
class Line:
    """One corpus line: input, what the reader returns now, and the right answer if different."""

    text: str
    current: str
    correct: str | None
    where: str


def _line(fields: list[str], where: str, *, wrong: bool) -> Line:
    wanted = KNOWN_WRONG_COLUMNS if wrong else CURRENT_COLUMNS
    if len(fields) != wanted or not all(fields):
        raise ValueError(f"{where}: expected {wanted} tab-separated columns, got {fields!r}")
    if wrong and fields[1] == fields[2]:
        raise ValueError(f"{where}: a known_wrong line reads correctly; move it up")
    return Line(fields[0], fields[1], fields[2] if wrong else None, where)


def load(path: Path) -> tuple[Line, ...]:
    """Read ``text<TAB>current`` lines, then ``text<TAB>current<TAB>correct`` after the marker."""
    lines: list[Line] = []
    wrong = False
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip() or raw.startswith("#"):
            continue
        if raw.strip() == KNOWN_WRONG:
            wrong = True
            continue
        lines.append(_line(raw.split("\t"), f"{path.name}:{number}", wrong=wrong))
    texts = [line.text for line in lines]
    repeated = sorted({text for text in texts if texts.count(text) > 1})
    if repeated:
        raise ValueError(f"{path.name}: lines repeat {repeated!r}")
    return tuple(lines)


def current(path: Path) -> list[object]:
    """Every line, to check that the reader still returns what the corpus records."""
    return [pytest.param(line, id=line.where) for line in load(path)]


def corrections(path: Path) -> list[object]:
    """The known_wrong lines, expected to fail until a fix makes them read correctly."""
    reason = "known wrong: a fix flips this, then move the line above the marker"
    mark = pytest.mark.xfail(strict=True, reason=reason)
    return [pytest.param(line, id=line.where, marks=mark) for line in load(path) if line.correct]


def numbers(found: Iterable[ParsedNumber]) -> str:
    """``value`` with ``~`` when inexact and ``@start:end``, joined by ``; ``; ``-`` for none."""
    rendered = [
        f"{item.value}{'' if item.exact else INEXACT}@{item.start}:{item.end}" for item in found
    ]
    return SEPARATOR.join(rendered) or NOTHING


def quantity(read: Callable[[str], ParsedQuantity], text: str) -> str:
    """``value unit`` with ``~`` when inexact, or ``!`` when the reader refuses the text."""
    try:
        found = read(text)
    except ValueError:
        return REFUSED
    return f"{found.value}{'' if found.exact else INEXACT} {found.unit}"


def check(line: Line, actual: str, *, expected: str | None = None) -> None:
    """Compare a rendered reading with the corpus and name the line, input and both values."""
    wanted = line.current if expected is None else expected
    assert actual == wanted, (
        f"{line.where}: {line.text!r}\n  expected {wanted}\n  actual   {actual}"
    )
