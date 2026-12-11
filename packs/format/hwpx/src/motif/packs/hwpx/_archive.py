"""HWPX parts: the mimetype, the manifest and its sections, through the shared archive."""

import posixpath
import re
from xml.etree import ElementTree

from motif.packs.hwpx import _body
from motif.packs.hwpx._shared.archive import Archive, local

MODULE = "packs/hwpx/_archive.py"
MIMETYPE = "application/hwp+zip"
MANIFEST = "Contents/content.hpf"
MAX_SECTIONS = 1024
MAX_MIMETYPE_BYTES = 256
SECTION = re.compile(r"(?:^|/)section[0-9]+\.xml$", re.IGNORECASE)


def _resolve(archive: Archive, href: str) -> str:
    path = posixpath.normpath(href.lstrip("/"))
    if path.startswith(".."):
        raise ValueError(f"{MODULE}: {MANIFEST}: {href!r} points outside the archive")
    for name in (path, posixpath.join("Contents", path)):
        if name in archive.names:
            return name
    raise ValueError(f"{MODULE}: {href}: part listed in the manifest is missing")


def _section_names(archive: Archive) -> list[str]:
    if MANIFEST not in archive.names:
        raise ValueError(f"{MODULE}: {MANIFEST}: missing part")
    manifest = archive.xml(MANIFEST)
    items: dict[str, str] = {}
    for element in manifest.iter():
        href = element.get("href")
        if local(element.tag) == "item" and href and SECTION.search(href):
            items.setdefault(element.get("id", href), href)
    spine = [
        element.get("idref", "")
        for element in manifest.iter()
        if local(element.tag) == "itemref" and element.get("idref") in items
    ]
    order = dict.fromkeys(spine or items)
    if not order:
        raise ValueError(f"{MODULE}: {MANIFEST}: lists no sections")
    if len(order) > MAX_SECTIONS:
        raise ValueError(f"{MODULE}: {MANIFEST}: more than {MAX_SECTIONS} sections")
    names = list(dict.fromkeys(_resolve(archive, items[key]) for key in order))
    archive.reserve(names)
    return names


def _check_mimetype(archive: Archive) -> None:
    if "mimetype" not in archive.names:
        raise ValueError(f"{MODULE}: mimetype: missing part; not an HWPX document")
    if archive.archive.getinfo("mimetype").file_size > MAX_MIMETYPE_BYTES:
        raise ValueError(f"{MODULE}: mimetype: part is larger than {MAX_MIMETYPE_BYTES} bytes")
    mimetype = archive.read("mimetype").decode("ascii", "replace").strip()
    if mimetype != MIMETYPE:
        raise ValueError(f"{MODULE}: mimetype: {mimetype!r} is not {MIMETYPE!r}")


def sections(data: bytes) -> tuple[ElementTree.Element, ...]:
    with Archive(MODULE, data) as archive:
        _check_mimetype(archive)
        return tuple(_body.accepted(archive.xml(name)) for name in _section_names(archive))
