"""Open Packaging Conventions: the content types, relationships and main part of a package."""

import posixpath
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import unquote
from xml.etree.ElementTree import Element

CONTENT_TYPES = "[Content_Types].xml"
ROOT_RELATIONSHIPS = "_rels/.rels"
MAIN = "officeDocument"


class Parts(Protocol):
    module: str
    names: frozenset[str]

    def xml(self, name: str) -> Element: ...


@dataclass(frozen=True)
class Relation:
    """``target`` is the part's name in the archive, or ``None`` when external or absent."""

    id: str
    kind: str
    target: str | None


def _local(tag: str) -> str:
    return tag.rpartition("}")[2]


def relation_id(element: Element) -> str | None:
    """The namespaced ``r:id`` of an element, apart from any plain ``id`` it also has."""
    return next(
        (value for key, value in element.attrib.items() if key[:1] == "{" and _local(key) == "id"),
        None,
    )


def _relationships(part: str) -> str:
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", f"{name}.rels")


class Package:
    """Part names are matched without regard to ASCII case, as the conventions require."""

    def __init__(self, parts: Parts) -> None:
        self.parts = parts
        self.module = parts.module
        self.names = {name.lower(): name for name in parts.names}
        self.defaults: dict[str, str] = {}
        self.overrides: dict[str, str] = {}

    def find(self, name: str) -> str | None:
        return self.names.get(name.lower())

    def _target(self, source: str, href: str) -> str | None:
        reference = unquote(href).partition("#")[0]
        if reference.startswith("/"):
            path = posixpath.normpath(reference.lstrip("/"))
        else:
            path = posixpath.normpath(posixpath.join(posixpath.dirname(source), reference))
        if path == "." or path.startswith(".."):
            raise ValueError(f"{self.module}: {source or '/'}: {href!r} points outside the package")
        return self.find(path)

    def relations(self, part: str) -> tuple[Relation, ...]:
        """The relationships of ``part`` (``""`` for the package), in document order."""
        name = self.find(_relationships(part)) if part else self.find(ROOT_RELATIONSHIPS)
        if name is None:
            return ()
        found: list[Relation] = []
        for element in self.parts.xml(name).iter():
            if _local(element.tag) != "Relationship":
                continue
            external = element.get("TargetMode", "").lower() == "external"
            href = element.get("Target", "")
            target = None if external or not href else self._target(part, href)
            kind = element.get("Type", "").rpartition("/")[2]
            found.append(Relation(element.get("Id", ""), kind, target))
        return tuple(found)

    def related(self, part: str, kind: str) -> str | None:
        """The first part ``part`` relates to as ``kind``; ``None`` when there is none."""
        return next(
            (relation.target for relation in self.relations(part) if relation.kind == kind), None
        )

    def content_type(self, part: str) -> str | None:
        """The content type of ``part``, known once ``main`` has read the package's list."""
        override = self.overrides.get(part.lower())
        if override is not None:
            return override
        return self.defaults.get(posixpath.splitext(part)[1].lstrip(".").lower())

    def _read_types(self) -> None:
        name = self.find(CONTENT_TYPES)
        if name is None:
            raise ValueError(
                f"{self.module}: {CONTENT_TYPES}: missing part; not an Office Open XML package"
            )
        for element in self.parts.xml(name).iter():
            kind, value = _local(element.tag), element.get("ContentType", "")
            if kind == "Default":
                self.defaults.setdefault(element.get("Extension", "").lower(), value)
            elif kind == "Override":
                self.overrides.setdefault(element.get("PartName", "").lstrip("/").lower(), value)

    def main(self, accepted: frozenset[str]) -> str:
        """The main document part, refused unless its content type is one of ``accepted``."""
        self._read_types()
        relations = [relation for relation in self.relations("") if relation.kind == MAIN]
        if not relations:
            raise ValueError(f"{self.module}: {ROOT_RELATIONSHIPS}: names no main document part")
        part = relations[0].target
        if part is None:
            raise ValueError(f"{self.module}: {ROOT_RELATIONSHIPS}: the main part is missing")
        found = self.content_type(part)
        if found not in accepted:
            raise ValueError(f"{self.module}: {part}: content type {found!r} is not accepted here")
        return part
