"""The parts of a presentation: its slides in show order and their notes."""

from collections.abc import Iterator
from dataclasses import dataclass
from xml.etree.ElementTree import Element

from motif.packs.pptx._shared.archive import Archive, local
from motif.packs.pptx._shared.package import Package, relation_id

MODULE = "packs/pptx/_presentation.py"
MAIN_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
        "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
        "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
        "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
        "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
        "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
    }
)
MAX_SLIDES = 1024


@dataclass(frozen=True)
class Listed:
    part: str
    notes: str | None


def children(element: Element | None, name: str) -> Iterator[Element]:
    return iter(()) if element is None else (item for item in element if local(item.tag) == name)


def child(element: Element | None, name: str) -> Element | None:
    return next(children(element, name), None)


def slides(archive: Archive, *, notes: bool) -> tuple[Listed, ...]:
    """Slide parts in show order, with their notes part when ``notes`` asks for it."""
    package = Package(archive)
    main = package.main(MAIN_TYPES)
    targets = {
        relation.id: relation.target
        for relation in package.relations(main)
        if relation.kind == "slide"
    }
    found: list[Listed] = []
    for listing in children(archive.xml(main), "sldIdLst"):
        for entry in children(listing, "sldId"):
            if len(found) == MAX_SLIDES:
                raise ValueError(f"{MODULE}: {main}: more than {MAX_SLIDES} slides")
            part = targets.get(relation_id(entry) or "")
            if part is None:
                raise ValueError(f"{MODULE}: {main}: slide {len(found) + 1}: its part is missing")
            found.append(Listed(part, package.related(part, "notesSlide") if notes else None))
    archive.reserve(
        name for listed in found for name in (listed.part, listed.notes) if name is not None
    )
    return tuple(found)
