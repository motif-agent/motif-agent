"""Assemble the branded Pages entry and the existing single-file guide."""

import json
import sys
from pathlib import Path
from runpy import run_path
from shutil import copyfile, copytree

PAGES = Path(__file__).resolve().parent
ROOT = PAGES.parents[1]
GUIDE = ROOT / "guide/generator"


def build():
    sys.path.insert(0, str(GUIDE))
    import dg

    target = ROOT / "_site"
    target.mkdir(exist_ok=True)
    head = (PAGES / "head.html").read_text(encoding="utf-8")
    home = (PAGES / "home.html").read_text(encoding="utf-8")
    demo = (GUIDE / "start/demo.py").read_text(encoding="utf-8")
    build_guide = run_path(str(GUIDE / "build.py"))["build"]
    guide = build_guide(embed_code_styles=False)
    code_view = run_path(str(GUIDE / "code_view.py"))
    home = code_view["highlight_blocks"](home).replace("%%RUNTIME_MAP%%", dg.bilingual("home_runtime"))
    sitemap = json.loads((GUIDE / "sitemap.json").read_text(encoding="utf-8"))
    catalog_json = json.dumps(sitemap, ensure_ascii=False).replace("<", "\\u003c")
    (target / "index.html").write_text(
        head + home.replace("%%DEMO_CODE%%", code_view["highlight"](demo, "python"))
        + '\n<script id="docs-catalog" type="application/json">' + catalog_json + '</script>'
        + '\n<div id="documentation"></div>'
        + '\n<template id="documentation-source">' + guide + '</template>'
        + '\n</body></html>\n',
        encoding="utf-8",
    )
    for name in ("home.css", "home.js", "docs.css", "docs.js", "navigation.css"):
        copyfile(PAGES / name, target / name)
    copyfile(GUIDE / "code_view.css", target / "code-view.css")
    (target / "diagrams.css").write_text(dg.css() + "\n", encoding="utf-8")
    copyfile(ROOT / ".github/assets/social-preview.png", target / "social-preview.png")
    copyfile(ROOT / ".github/assets/logo.svg", target / "favicon.svg")
    copytree(ROOT / ".github/assets", target / "assets", dirs_exist_ok=True)
    (target / ".nojekyll").touch()


if __name__ == "__main__":
    build()
