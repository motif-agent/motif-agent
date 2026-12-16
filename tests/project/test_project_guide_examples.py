import html
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "guide" / "content"
SNIPPETS = ROOT / "guide" / "generator" / "snippets"
LANGUAGES = ("en", "ko")
RUN_AND_OUTPUT = re.compile(
    r"<code>python (?P<name>\S+\.py)</code></pre>\s*"
    r'<pre class="code" data-language="txt" tabindex="0"><code>(?P<output>.*?)</code></pre>',
    re.S,
)


def shown_outputs(language: str) -> dict[str, str]:
    shown: dict[str, str] = {}
    for page in sorted((CONTENT / language).glob("*.html")):
        for match in RUN_AND_OUTPUT.finditer(page.read_text(encoding="utf-8")):
            if (SNIPPETS / match["name"]).is_file():
                shown[match["name"]] = html.unescape(match["output"])
    return shown


def test_both_languages_show_the_same_snippet_outputs() -> None:
    assert shown_outputs("en") == shown_outputs("ko")


@pytest.mark.parametrize("name", sorted(shown_outputs("en")))
def test_a_guide_snippet_prints_what_the_guide_shows(name: str) -> None:
    ran = subprocess.run(
        [sys.executable, name],
        cwd=SNIPPETS,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.rstrip("\n") == shown_outputs("en")[name]
