"""Assemble the branded Pages entry and the existing single-file guide."""

import json
from html import escape
from io import StringIO
from keyword import iskeyword
from pathlib import Path
from shutil import copyfile
from tokenize import NAME, STRING, generate_tokens

PAGES = Path(__file__).resolve().parent
ROOT = PAGES.parents[1]


def highlight_python(source):
    """Apply lightweight syntax highlighting without a build dependency."""
    lines = source.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    fragments = []
    cursor = 0
    for token in generate_tokens(StringIO(source).readline):
        kind = None
        if token.type == STRING:
            kind = "string"
        elif token.type == NAME:
            if iskeyword(token.string):
                kind = "keyword"
            elif token.string in {"Runtime", "OperationKind", "Verdict", "agent", "verifier"}:
                kind = "name"
        if kind:
            start = offsets[token.start[0] - 1] + token.start[1]
            end = offsets[token.end[0] - 1] + token.end[1]
            fragments.extend((
                escape(source[cursor:start]),
                f'<span class="py-{kind}">{escape(source[start:end])}</span>',
            ))
            cursor = end
    return "".join(fragments) + escape(source[cursor:])


def build():
    target = ROOT / "_site"
    target.mkdir(exist_ok=True)
    head = (PAGES / "head.html").read_text(encoding="utf-8")
    home = (PAGES / "home.html").read_text(encoding="utf-8")
    demo = (PAGES / "demo.py").read_text(encoding="utf-8")
    guide = (ROOT / "guide/index.html").read_text(encoding="utf-8")
    highlighted = highlight_python(demo)
    getting_started = (PAGES / "getting-started.html").read_text(encoding="utf-8")
    start = '<main id="main" tabindex="-1">'
    changes = {
        start: start + getting_started.replace("%%DEMO_CODE%%", highlighted),
        'var h = (location.hash || "#home").slice(1);': "var h = window.motifDocs.parseRoute().page;",
        'if (ORDER.indexOf(h) < 0)': 'if (!document.getElementById("v-" + h))',
        '  buildToc(view);\n': '',
        '  window.scrollTo(0, 0);\n}': '  window.motifDocs.onRoute(view);\n}',
    }
    for original, replacement in changes.items():
        if guide.count(original) != 1:
            raise ValueError(f"Checked-in guide no longer matches Pages integration: {original!r}")
        guide = guide.replace(original, replacement, 1)
    catalog = json.loads((PAGES / "docs-catalog.json").read_text(encoding="utf-8"))
    catalog_json = json.dumps(catalog, ensure_ascii=False).replace("<", "\\u003c")
    (target / "index.html").write_text(
        head + home.replace("%%DEMO_CODE%%", highlighted)
        + '\n<script id="docs-catalog" type="application/json">' + catalog_json + '</script>'
        + '\n<div id="documentation"></div>'
        + '\n<template id="documentation-source">' + guide + '</template>'
        + '\n</body></html>\n',
        encoding="utf-8",
    )
    for name in ("home.css", "home.js", "docs.css", "docs.js"):
        copyfile(PAGES / name, target / name)
    copyfile(ROOT / ".github/assets/social-preview.png", target / "social-preview.png")
    (target / ".nojekyll").touch()


if __name__ == "__main__":
    build()
