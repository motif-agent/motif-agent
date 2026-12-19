"""The sheets of an XLSX workbook: typed cell values, formulas and merged ranges."""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from decimal import Decimal
from types import MappingProxyType
from xml.etree.ElementTree import Element

from tystio.packs._shared.archive import Archive
from tystio.packs.xlsx import _dates, _formulas, _references, _workbook
from tystio.packs.xlsx._workbook import Book, child, children, rich_text, unescaped

MODULE = "packs/xlsx/sheet.py"
MAX_CHARACTERS = 32 * 1024 * 1024
MAX_VALUE_LENGTH = 64
NUMBER = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]{1,4})?")
INDEX = re.compile(r"[0-9]{1,9}")
BOOLEANS = MappingProxyType({"0": False, "1": True})


@dataclass(frozen=True)
class CellError:
    """A formula error such as ``#DIV/0!``, kept apart from text."""

    code: str


type Value = str | Decimal | bool | date | datetime | time | CellError


@dataclass(frozen=True)
class Cell:
    """``value`` is the saved result or ``None``; a shared formula that can't move is ``#REF!``."""

    reference: str
    row: int
    column: int
    value: Value | None
    formula: str | None


@dataclass(frozen=True)
class Sheet:
    name: str
    visible: bool
    cells: tuple[Cell, ...]
    merged: tuple[str, ...]


class _Budget:
    def __init__(self) -> None:
        self.characters = 0

    def spend(self, value: Value | None, where: str) -> None:
        """Count text values and formulas against the workbook's limit of characters."""
        if isinstance(value, str):
            self.characters += len(value)
            if self.characters > MAX_CHARACTERS:
                raise ValueError(
                    f"{MODULE}: {where}: more than {MAX_CHARACTERS} characters of text"
                )


def _stored(cell: Element) -> str | None:
    """The saved value's text; an empty ``<v>``, as written with every formula, is no value."""
    value = child(cell, "v")
    return None if value is None else value.text or None


def _number(cell: Element, book: Book, where: str) -> Value | None:
    text = _stored(cell)
    if text is None:
        return None
    text = text.strip()
    if len(text) > MAX_VALUE_LENGTH or not NUMBER.fullmatch(text):
        raise ValueError(f"{MODULE}: {where}: {text[:MAX_VALUE_LENGTH]!r} is not a number")
    style = cell.get("s", "0")
    index = int(style) if INDEX.fullmatch(style) else len(book.kinds)
    shown = book.kinds[index] if index < len(book.kinds) else _dates.Kind.NUMBER
    return _dates.converted(Decimal(text), shown, date1904=book.date1904)


def _shared(cell: Element, book: Book, where: str) -> Value | None:
    text = _stored(cell)
    if text is None:
        return None
    if not INDEX.fullmatch(text.strip()) or int(text) >= len(book.strings):
        raise ValueError(f"{MODULE}: {where}: {text[:MAX_VALUE_LENGTH]!r} is no shared string")
    return book.strings[int(text)]


def _inline(cell: Element, _book: Book, _where: str) -> Value | None:
    found = child(cell, "is")
    return None if found is None else rich_text(found)


def _formula_text(cell: Element, _book: Book, _where: str) -> Value | None:
    text = _stored(cell)
    return None if text is None else unescaped(text)


def _boolean(cell: Element, _book: Book, where: str) -> Value | None:
    text = _stored(cell)
    if text is None:
        return None
    if text.strip() not in BOOLEANS:
        raise ValueError(f"{MODULE}: {where}: {text[:MAX_VALUE_LENGTH]!r} is not a boolean")
    return BOOLEANS[text.strip()]


def _error(cell: Element, _book: Book, _where: str) -> Value | None:
    text = _stored(cell)
    return None if text is None else CellError(text)


def _moment(cell: Element, _book: Book, where: str) -> Value | None:
    text = _stored(cell)
    if text is None:
        return None
    text = text.strip()
    try:
        if len(text) > MAX_VALUE_LENGTH:
            raise ValueError(text)
        if "T" in text[1:] or " " in text:
            return datetime.fromisoformat(text)
        return time.fromisoformat(text) if ":" in text else date.fromisoformat(text)
    except ValueError:
        raise ValueError(
            f"{MODULE}: {where}: {text[:MAX_VALUE_LENGTH]!r} is not an ISO 8601 date"
        ) from None


READERS: MappingProxyType[str, Callable[[Element, Book, str], Value | None]] = MappingProxyType(
    {
        "n": _number,
        "s": _shared,
        "inlineStr": _inline,
        "str": _formula_text,
        "b": _boolean,
        "e": _error,
        "d": _moment,
    }
)


def _value(cell: Element, book: Book, where: str) -> Value | None:
    reader = READERS.get(cell.get("t", "n"))
    if reader is None:
        raise ValueError(f"{MODULE}: {where}: {cell.get('t')!r} is not a cell type")
    return reader(cell, book, where)


type _Anchor = tuple[int, int, str]


class _Formulas:
    """Formulas by cell; a shared one (ECMA-376 18.3.1.40) moves from the cell with its text."""

    def __init__(self, *, wanted: bool) -> None:
        self.wanted = wanted
        self.anchors: dict[str, _Anchor] = {}
        self.waiting: list[tuple[int, str, int, int]] = []

    def read(self, cell: Element, at: int, column: int, index: int) -> str | None:
        found = child(cell, "f") if self.wanted else None
        if found is None:
            return None
        shared = found.get("t") == "shared"
        group = found.get("si")
        if found.text:
            if shared and group is not None:
                self.anchors.setdefault(group, (at, column, found.text))
            return found.text
        if not shared:
            return None
        if group is None:
            return _formulas.UNRESOLVED
        anchor = self.anchors.get(group)
        if anchor is None:
            self.waiting.append((index, group, at, column))
            return _formulas.UNRESOLVED
        return _moved(anchor, at, column)

    def settle(self, cells: list[Cell], budget: _Budget, part: str) -> None:
        """Move the formulas of cells that came before the cell holding their text."""
        for index, group, at, column in self.waiting:
            anchor = self.anchors.get(group)
            if anchor is not None:
                formula = _moved(anchor, at, column)
                budget.spend(formula, part)
                cells[index] = replace(cells[index], formula=formula)


def _moved(anchor: _Anchor, at: int, column: int) -> str:
    row, left, text = anchor
    return _formulas.moved(text, at - row, column - left)


def _row(given: str | None, previous: int, part: str) -> int:
    if given is None:
        return previous + 1
    if not INDEX.fullmatch(given) or not 1 <= int(given) <= _references.MAX_ROWS:
        raise ValueError(f"{MODULE}: {part}: {given[:MAX_VALUE_LENGTH]!r} is not a row number")
    return int(given)


def _cells(root: Element, book: Book, part: str, *, formulas: bool, budget: _Budget) -> list[Cell]:
    found: list[Cell] = []
    seen: set[tuple[int, int]] = set()
    written = _Formulas(wanted=formulas)
    row = 0
    for data in children(root, "sheetData"):
        for line in children(data, "row"):
            row = _row(line.get("r"), row, part)
            column = 0
            for cell in children(line, "c"):
                reference = cell.get("r")
                at, column = (
                    (row, column + 1)
                    if reference is None
                    else _references.position(reference, part)
                )
                name = _references.name(at, column)
                if (at, column) in seen:
                    raise ValueError(f"{MODULE}: {part}: cell {name} appears twice")
                seen.add((at, column))
                value = _value(cell, book, f"{part}: {name}")
                formula = written.read(cell, at, column, len(found))
                if value is not None or formula is not None:
                    budget.spend(value, part)
                    budget.spend(formula, part)
                    found.append(Cell(name, at, column, value, formula))
    written.settle(found, budget, part)
    return found


def _merged(root: Element, part: str) -> tuple[str, ...]:
    return tuple(
        str(_references.area(item.get("ref", ""), part))
        for merges in children(root, "mergeCells")
        for item in children(merges, "mergeCell")
    )


def read(archive: Archive, book: Book, *, formulas: bool) -> tuple[Sheet, ...]:
    budget = _Budget()
    found: list[Sheet] = []
    for listed in book.sheets:
        if listed.part is None:
            found.append(Sheet(listed.name, listed.visible, (), ()))
            continue
        root = archive.xml(listed.part)
        cells = _cells(root, book, listed.part, formulas=formulas, budget=budget)
        found.append(Sheet(listed.name, listed.visible, tuple(cells), _merged(root, listed.part)))
    return tuple(found)


def extract(data: bytes, *, name: str | None = None, formulas: bool = False) -> tuple[Sheet, ...]:
    """Sheets in workbook order, or only ``name``; numbers are exact and dated cells are dates."""
    with Archive(_workbook.MODULE, data) as archive:
        return read(archive, _workbook.read(archive, name), formulas=formulas)


__all__ = ["Cell", "CellError", "Sheet", "Value", "extract"]
