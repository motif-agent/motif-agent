"""A PDF's interactive (AcroForm) fields: full name, kind and typed value, in document order."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, PdfObject, TextStringObject

from tystio.packs.pdf import _reader

MODULE = "packs/pdf/form.py"
MAX_VALUE_CHARS = 100_000
MAX_NAME_CHARS = 4096
RADIO = 1 << 15
PUSHBUTTON = 1 << 16
INHERITED = ("/FT", "/Ff", "/V")
type FieldValue = str | bool | tuple[str, ...] | None
type _Typed = tuple[FieldKind, FieldValue] | None


class FieldKind(StrEnum):
    TEXT = "text"
    CHECKBOX = "checkbox"
    RADIO = "radio"
    CHOICE = "choice"
    SIGNATURE = "signature"


@dataclass(frozen=True)
class FormField:
    name: str
    kind: FieldKind
    value: FieldValue


@dataclass(frozen=True)
class _Node:
    field: DictionaryObject
    name: str
    inherited: MappingProxyType[str, PdfObject]
    depth: int


def _text(value: PdfObject | None) -> str | None:
    return str(value) if isinstance(value, TextStringObject) else None


def _choice(value: PdfObject | None) -> FieldValue:
    if isinstance(value, ArrayObject):
        found = (_text(_reader.resolved(entry)) for entry in value)
        return tuple(item for item in found if item is not None)
    return _text(value)


def _state(value: PdfObject | None) -> str | None:
    return str(value)[1:] if isinstance(value, NameObject) and value != "/Off" else None


def _checked(value: PdfObject | None) -> bool | None:
    return value != "/Off" if isinstance(value, NameObject) else None


def _signed(value: PdfObject | None) -> bool:
    return value is not None


def _button(flags: int, value: PdfObject | None) -> _Typed:
    if flags & PUSHBUTTON:
        return None
    if flags & RADIO:
        return FieldKind.RADIO, _state(value)
    return FieldKind.CHECKBOX, _checked(value)


type _Reading = tuple[FieldKind, Callable[[PdfObject | None], FieldValue]]
READINGS: MappingProxyType[str, _Reading] = MappingProxyType(
    {
        "/Tx": (FieldKind.TEXT, _text),
        "/Ch": (FieldKind.CHOICE, _choice),
        "/Sig": (FieldKind.SIGNATURE, _signed),
    }
)


def _typed(kind: object, flags: int, value: PdfObject | None) -> _Typed:
    if not isinstance(kind, NameObject):
        return None
    if kind == "/Btn":
        return _button(flags, value)
    reading = READINGS.get(kind)
    return None if reading is None else (reading[0], reading[1](value))


def _size(value: FieldValue) -> int:
    if isinstance(value, tuple):
        return sum(len(item) for item in value)
    return len(value) if isinstance(value, str) else 0


def _field(node: _Node) -> FormField | None:
    flags = _reader.resolved(node.inherited.get("/Ff"))
    found = _typed(
        _reader.resolved(node.inherited.get("/FT")),
        flags if isinstance(flags, int) else 0,
        _reader.resolved(node.inherited.get("/V")),
    )
    if found is None or not node.name:
        return None
    if _size(found[1]) > MAX_VALUE_CHARS:
        raise _reader.PdfRefused(f"{MODULE}: {node.name}: value of more than {MAX_VALUE_CHARS}")
    return FormField(node.name, *found)


def _children(node: _Node) -> list[_Node]:
    kids = _reader.resolved(node.field.get("/Kids"))
    found = (_reader.resolved(kid) for kid in kids) if isinstance(kids, ArrayObject) else ()
    fields = [kid for kid in found if isinstance(kid, DictionaryObject) and "/T" in kid]
    if fields and node.depth >= _reader.MAX_DEPTH:
        raise _reader.PdfRefused(f"{MODULE}: {node.name}: fields nested over {_reader.MAX_DEPTH}")
    return [_node(child, node) for child in fields]


def _node(field: DictionaryObject, parent: _Node | None) -> _Node:
    part = _text(_reader.resolved(field.get("/T"))) or ""
    above = "" if parent is None else parent.name
    name = f"{above}.{part}" if above and part else above or part
    if len(name) > MAX_NAME_CHARS:
        raise _reader.PdfRefused(f"{MODULE}: field: name of more than {MAX_NAME_CHARS}")
    inherited = {} if parent is None else dict(parent.inherited)
    inherited.update({key: field[key] for key in INHERITED if key in field})
    depth = 0 if parent is None else parent.depth + 1
    return _Node(field, name, MappingProxyType(inherited), depth)


def _roots(reader: PdfReader) -> list[DictionaryObject]:
    form = _reader.resolved(reader.root_object.get("/AcroForm"))
    fields = _reader.resolved(form.get("/Fields")) if isinstance(form, DictionaryObject) else None
    if not isinstance(fields, ArrayObject):
        return []
    found = (_reader.resolved(item) for item in fields)
    return [item for item in found if isinstance(item, DictionaryObject)]


def _fields(reader: PdfReader) -> tuple[FormField, ...]:
    pending = [_node(root, None) for root in reversed(_roots(reader))]
    seen: set[int] = set()
    found: list[FormField] = []
    while pending:
        node = pending.pop()
        if id(node.field) in seen:
            continue
        seen.add(id(node.field))
        if len(seen) > _reader.MAX_ENTRIES:
            raise _reader.PdfRefused(f"{MODULE}: data: more than {_reader.MAX_ENTRIES} fields")
        children = _children(node)
        if children:
            pending.extend(reversed(children))
            continue
        field = _field(node)
        if field is not None:
            found.append(field)
    return tuple(found)


def extract(data: bytes, *, password: str | None = None) -> tuple[FormField, ...]:
    """Terminal fields; a value the kind cannot hold is ``None`` and push buttons are left out."""
    return _reader.read(data, _fields, password=password)


__all__ = ["FieldKind", "FieldValue", "FormField", "extract"]
