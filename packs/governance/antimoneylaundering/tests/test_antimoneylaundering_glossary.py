import re
from pathlib import Path

from tystio.packs.antimoneylaundering import glossary

SOURCE = Path(glossary.__file__).parent


def pack_text() -> str:
    paths = sorted(SOURCE.rglob("*.py"))
    return "\n".join(p.read_text(encoding="utf-8") for p in paths if p.name != "glossary.py")


def test_every_glossary_name_is_used_in_the_pack() -> None:
    text = pack_text().lower()
    unused = [
        name
        for name in glossary.TERMS.values()
        if not re.search(rf"(?<![a-z_]){name}(?![a-z_])", text)
    ]
    assert unused == []


def test_every_avoided_word_points_to_a_glossary_name() -> None:
    assert set(glossary.AVOID.values()) <= set(glossary.TERMS.values())
