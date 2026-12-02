"""Custom SVG technical diagrams for the Motif documentation."""

import re
import xml.etree.ElementTree as ET
from html import escape, unescape

from . import specs, tokens
from .kit import Diagram

__all__ = ["figure", "standalone", "bilingual", "names", "css", "Diagram"]


def names():
    return sorted(specs.REGISTRY)


def css():
    return tokens.docs_css()


def build(name, lang):
    return specs.REGISTRY[name](lang)


def figure(name, lang):
    """Theme-linked inline figure used in the guide."""
    diagram = build(name, lang)
    caption = f"<figcaption>{escape(diagram.title)}</figcaption>"
    label = escape(diagram.title, quote=True)
    return (f'<figure class="dg" data-diagram="{name}"><div class="dg-scroll" role="group" tabindex="0" aria-label="{label}">'
            f"{diagram.svg()}</div>{caption}</figure>")


def standalone(name, lang, theme):
    """Self-contained SVG asset with literal colors, for GitHub README."""
    palette = tokens.DARK if theme == "dark" else tokens.LIGHT
    diagram = build(name, lang)
    return diagram.svg(extra_style=tokens.standalone_css(palette), standalone=True, bg=True)


TEXT = re.compile(r"(<(?:text|title|desc)\b[^>]*)(>)(.*?)(</(?:text|title|desc)>)", re.S)


def bilingual(name):
    """Inline SVG for a page that switches language in place: English text carries data-ko."""
    english, korean = build(name, "en").svg(), build(name, "ko").svg()
    translated = [match.group(3) for match in TEXT.finditer(korean)]
    counter = iter(translated)

    def mark(match):
        other = next(counter)
        if other == match.group(3):
            return match.group(0)
        attribute = escape(unescape(other), quote=True)
        return f'{match.group(1)} data-ko="{attribute}"{match.group(2)}{match.group(3)}{match.group(4)}'

    return TEXT.sub(mark, english)


def validate():
    """Parse every diagram in both languages and both themes; raise on malformed SVG."""
    for name in names():
        for lang in ("en", "ko"):
            ET.fromstring(build(name, lang).svg(standalone=True))
            for theme in ("light", "dark"):
                ET.fromstring(standalone(name, lang, theme))
