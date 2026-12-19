import argparse
import html
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = HERE.parent / "index.html"
LANGUAGES = ("ko", "en")


class Content(HTMLParser):

    def __init__(self, source):
        super().__init__()
        self.anchors = []
        self.links = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"h2", "h3"} or (tag == "tr" and "id" in attrs):
            self.anchors.append(attrs["id"])
        if tag == "a" and attrs.get("href", "").startswith("#"):
            self.links.append(attrs["href"][1:])


def read(path):
    return path.read_text(encoding="utf-8")


def script_json(value):
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def build(*, embed_code_styles=True):
    sys.path.insert(0, str(HERE))
    import dg

    highlight_blocks = run_path(str(HERE / "code_view.py"))["highlight_blocks"]
    catalog = json.loads(read(HERE / "sitemap.json"))
    items = [item for group in catalog["categories"] for item in group["items"]]
    order = [item["id"] for item in items]
    if len(order) != len(set(order)):
        raise ValueError("Duplicate documentation page ID")

    snippets = {
        "DEMO": HERE / "start/demo.py",
        "FIRST_AGENT": HERE / "snippets/first_agent.py",
        "FIRST_POLICY": HERE / "snippets/first_policy.py",
        "FIRST_VERIFICATION": HERE / "snippets/first_verification.py",
        "SERVICE": HERE / "snippets/service.py",
        "OUTPUT_GATE": HERE / "snippets/output_gate.py",
        "POLICY_BUNDLE": HERE / "snippets/policy_bundle.py",
        "SECURE": HERE / "snippets/secure_app.py",
        "EFFECTS": HERE / "snippets/effects.py",
        "EVIDENCE": HERE / "snippets/evidence.py",
        "STREAM": HERE / "snippets/stream.py",
        "CUSTOM_VERIFIER": HERE / "snippets/custom_verifier.py",
        "CUSTOM_RULE": HERE / "snippets/custom_rule.py",
        "AUDIT_SINK": HERE / "snippets/audit_sink.py",
        "AUDIT_STORAGE": HERE / "snippets/audit_storage.py",
        "RECORD_REPLAY": HERE / "snippets/record_replay.py",
        "POLICY_STATE": HERE / "snippets/policy_state.py",
        "DELEGATION": HERE / "snippets/delegation.py",
        "MCP_TOOLS": HERE / "snippets/mcp_tools.py",
        "TOOL_BRIDGE": HERE / "snippets/tool_bridge.py",
        "MODEL_PROXY": HERE / "snippets/model_proxy.py",
        "ASSURANCE_CHECKS": HERE / "snippets/assurance_checks.py",
        "APPROVALS": HERE / "snippets/approvals.py",
        "HUMAN_REVIEW": HERE / "snippets/human_review.py",
        "CUSTOM_PACK": HERE / "snippets/custom_pack.py",
        "ANTHROPIC_AGENT": HERE / "models/anthropic_agent.py",
        "OPENAI_AGENT": HERE / "models/openai_agent.py",
        "TEST_SUPPORT": HERE / "testing/support.py",
        "TEST_TESTS": HERE / "testing/test_support.py",
    }
    code = {name: html.escape(read(path).rstrip()) for name, path in snippets.items()}
    pages, anchors, links = [], {}, []
    for item in items:
        page_id = item["id"]
        localized = []
        for language in LANGUAGES:
            path = ROOT / item["source"].format(lang=language)
            body = read(path)
            for name, snippet in code.items():
                body = body.replace(f"%%{name}_CODE%%", snippet)
            for name in dg.names():
                body = body.replace(f"%%DIAGRAM:{name}%%", dg.figure(name, language))
            content = Content(body)
            if len(content.anchors) != len(set(content.anchors)):
                raise ValueError(f"{path}: duplicate section ID")
            if anchors.setdefault(page_id, content.anchors) != content.anchors:
                raise ValueError(f"{path}: section IDs differ between languages")
            links.extend(content.links)
            for anchor in content.anchors:
                body = body.replace(f'id="{anchor}"', f'id="v-{page_id}-{anchor}"')
            localized.append(
                f'<template data-language="{language}"><h1>{html.escape(item[language])}</h1>'
                f"{highlight_blocks(body)}</template>"
            )
        pages.append(
            f'<section class="view" id="v-{page_id}" data-nav="{page_id}">'
            f'<article class="doc notranslate"></article>{"".join(localized)}</section>'
        )

    for destination in [*links, *catalog["aliases"].values()]:
        page, _, anchor = destination.partition("/")
        if page not in anchors or (anchor and anchor not in anchors[page]):
            raise ValueError(f"Unknown documentation destination: #{destination}")

    translations = json.loads(read(HERE / "i18n_en.json"))
    nav = []
    for group in catalog["categories"]:
        translations[group["ko"]] = group["en"]
        entries = []
        for item in group["items"]:
            translations[item["ko"]] = item["en"]
            id_, icon = item["id"], item["icon"]
            entries.append(
                f'<li><a class="nav-link" href="#{id_}" data-v="{id_}">'
                f'<svg class="ico" viewBox="0 0 24 24" data-ico="{icon}" aria-hidden="true"></svg>'
                f'<span>{html.escape(item["ko"])}</span></a></li>'
            )
        nav.append(f'<li class="nav-section"><span>{html.escape(group["ko"])}</span>'
                   f'<ul>{"".join(entries)}</ul></li>')

    replacements = {
        "CODE_STYLES": read(HERE / "code_view.css") if embed_code_styles else "",
        "DIAGRAM_STYLES": dg.css(),
        "NAV": "".join(nav),
        "VIEWS": "\n".join(pages),
        "I18N": script_json(translations),
        "ALIASES": script_json(catalog["aliases"]),
        "ANCHORS": script_json(anchors),
    }
    template = read(HERE / "template.html")
    for name, value in replacements.items():
        template = template.replace(f"%%{name}%%", value)
    return template


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the guide needs regeneration")
    args = parser.parse_args()
    page = (
        '<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<title>Tystio v0.4.0</title>\n</head>\n<body>\n'
        + build() + '</body>\n</html>\n'
    )
    if args.check:
        sys.path.insert(0, str(HERE))
        import dg

        dg.validate()
        if read(OUTPUT) != page:
            parser.error("guide/index.html is stale. Run guide/generator/build.py")
    else:
        OUTPUT.write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
