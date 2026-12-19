"""Golden corpora for heuristic text rules: each line pins the reading a reader must return."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import pytest

from tystio.agent.contracts import ParsedNumber, ParsedQuantity

NOTHING = "-"
REFUSED = "!"
INEXACT = "~"
SEPARATOR = "; "
COLUMNS = 2


@dataclass(frozen=True)
class Line:
    """One corpus line: the input and the reading the reader must return."""

    text: str
    expected: str
    where: str


def load(path: Path) -> tuple[Line, ...]:
    """Read ``text<TAB>expected`` lines; a wrong reading is fixed in code, never recorded."""
    lines: list[Line] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip() or raw.startswith("#"):
            continue
        where = f"{path.name}:{number}"
        fields = raw.split("\t")
        if len(fields) != COLUMNS or not all(fields):
            raise ValueError(f"{where}: expected {COLUMNS} tab-separated columns, got {fields!r}")
        lines.append(Line(fields[0], fields[1], where))
    texts = [line.text for line in lines]
    repeated = sorted({text for text in texts if texts.count(text) > 1})
    if repeated:
        raise ValueError(f"{path.name}: lines repeat {repeated!r}")
    return tuple(lines)


def cases(path: Path) -> list[object]:
    """Every line as a test case named by its place in the corpus."""
    return [pytest.param(line, id=line.where) for line in load(path)]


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


def check(line: Line, actual: str) -> None:
    """Compare a rendered reading with the corpus and name the line, input and both values."""
    assert actual == line.expected, (
        f"{line.where}: {line.text!r}\n  expected {line.expected}\n  actual   {actual}"
    )
