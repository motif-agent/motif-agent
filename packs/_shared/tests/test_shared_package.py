import importlib
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element

import pytest

from package_support import (
    STRICT_RELATIONSHIP,
    archive,
    content_types,
    package,
    relationships,
)

PACK = Path(__file__).parents[2].name
shared = importlib.import_module(f"motif.packs.{PACK}._shared.archive")
opc = importlib.import_module(f"motif.packs.{PACK}._shared.package")
MAIN_TYPE = "application/vnd.example.main+xml"
ACCEPTED = frozenset({MAIN_TYPE})


def opened(data: bytes) -> Any:
    return opc.Package(shared.Archive("m", data))


def test_the_main_part_is_found_through_the_package_relationships() -> None:
    data = package("doc/Main.xml", MAIN_TYPE, {"doc/Main.xml": "<main/>"})
    found = opened(data)
    assert found.main(ACCEPTED) == "doc/Main.xml"
    assert found.content_type("doc/main.xml") == MAIN_TYPE
    assert found.content_type("doc/other.XML") == "application/xml"
    assert found.content_type("doc/picture.png") is None


def test_part_names_match_without_regard_to_case() -> None:
    data = archive(
        {
            "[content_types].xml": content_types({"Doc/Main.xml": MAIN_TYPE}),
            "_RELS/.rels": relationships(("rId1", "officeDocument", "/doc/main.XML")),
            "Doc/Main.xml": "<main/>",
        }
    )
    assert opened(data).main(ACCEPTED) == "Doc/Main.xml"


def test_relationships_resolve_relative_absolute_external_and_absent_targets() -> None:
    links = relationships(
        ("rId1", "styles", "styles.xml"),
        ("rId2", f"{STRICT_RELATIONSHIP}/worksheet", "sheets/sheet%201.xml"),
        ("rId3", "image", "../media/a.png#frag"),
        ("rId4", "image", "/doc/missing.png"),
        ("rId5", "image", ""),
        external=(("rId6", "hyperlink", "https://example.invalid/"),),
    )
    data = package(
        "doc/main.xml",
        MAIN_TYPE,
        {
            "doc/main.xml": "<main/>",
            "doc/_rels/main.xml.rels": links,
            "doc/styles.xml": "<styles/>",
            "doc/sheets/sheet 1.xml": "<sheet/>",
            "media/a.png": b"png",
        },
    )
    found = opened(data)
    assert found.relations("doc/main.xml") == (
        opc.Relation("rId1", "styles", "doc/styles.xml"),
        opc.Relation("rId2", "worksheet", "doc/sheets/sheet 1.xml"),
        opc.Relation("rId3", "image", "media/a.png"),
        opc.Relation("rId4", "image", None),
        opc.Relation("rId5", "image", None),
        opc.Relation("rId6", "hyperlink", None),
    )
    assert found.related("doc/main.xml", "styles") == "doc/styles.xml"
    assert found.related("doc/main.xml", "numbering") is None
    assert found.relations("doc/styles.xml") == ()


@pytest.mark.parametrize("target", ["../../outside.xml", "..", "/"])
def test_a_target_outside_the_package_is_refused(target: str) -> None:
    data = archive(
        {
            "[Content_Types].xml": content_types({"main.xml": MAIN_TYPE}),
            "_rels/.rels": relationships(("rId1", "officeDocument", "main.xml")),
            "_rels/main.xml.rels": relationships(("rId1", "styles", target)),
            "main.xml": "<main/>",
        }
    )
    with pytest.raises(ValueError, match=f"^m: main.xml: '{target}' points outside the package$"):
        opened(data).relations("main.xml")


@pytest.mark.parametrize(
    ("parts", "message"),
    [
        ({"[Content_Types].xml": None}, r"\[Content_Types\].xml: missing part; not an Office"),
        ({"_rels/.rels": None}, "_rels/.rels: names no main document part"),
        (
            {"_rels/.rels": relationships(("r", "styles", "main.xml"))},
            "_rels/.rels: names no main document",
        ),
        ({"main.xml": None}, "_rels/.rels: the main part is missing"),
        (
            {"[Content_Types].xml": content_types({"main.xml": "text/plain"})},
            "main.xml: content type 'text/plain' is not accepted here",
        ),
    ],
)
def test_a_package_without_an_accepted_main_part_is_refused(
    parts: dict[str, str | None], message: str
) -> None:
    base: dict[str, str | None] = {
        "[Content_Types].xml": content_types({"main.xml": MAIN_TYPE}),
        "_rels/.rels": relationships(("rId1", "officeDocument", "main.xml")),
        "main.xml": "<main/>",
    }
    kept = {name: value for name, value in (base | parts).items() if value is not None}
    with pytest.raises(ValueError, match=f"^m: {message}"):
        opened(archive(kept)).main(ACCEPTED)


def test_the_first_declaration_of_a_type_wins() -> None:
    types = content_types({"main.xml": MAIN_TYPE, "MAIN.xml": "text/plain"}).replace(
        "</Types>", '<Default Extension="XML" ContentType="text/plain"/></Types>'
    )
    data = package("main.xml", MAIN_TYPE, {"main.xml": "<main/>", "[Content_Types].xml": types})
    found = opened(data)
    assert found.main(ACCEPTED) == "main.xml"
    assert found.content_type("other.xml") == "application/xml"


def test_the_relation_id_is_the_namespaced_one() -> None:
    element = Element("sldId", {"id": "256", "{urn:r}id": "rId2", "{urn:r}other": "x"})
    assert opc.relation_id(element) == "rId2"
    assert opc.relation_id(Element("sldId", {"id": "256"})) is None
