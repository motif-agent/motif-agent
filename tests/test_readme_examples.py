import contextlib
import io
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GATE_SECTIONS = {
    "README.md": "### Check an output from existing code",
    "README.ko.md": "### 기존 코드의 출력 검사하기",
}
SUPPORT_APP = "from motif.agent.devtools import AgentApp"


def fenced_after(name: str, heading: str, language: str) -> str:
    readme = (ROOT / name).read_text(encoding="utf-8")
    section = readme[readme.index(heading) :]
    fence = f"```{language}\n"
    start = section.index(fence) + len(fence)
    return section[start : section.index("```", start)]


def support_app_block(name: str) -> str:
    readme = (ROOT / name).read_text(encoding="utf-8")
    start = readme.index(SUPPORT_APP)
    return readme[start : readme.index("```", start)]


@pytest.mark.parametrize("name", GATE_SECTIONS)
def test_the_output_gate_example_prints_what_the_readme_shows(name: str) -> None:
    heading = GATE_SECTIONS[name]
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        code = fenced_after(name, heading, "python")
        # A real file name would make inspect read the README itself as Python source.
        exec(compile(code, f"<{name} example>", "exec"), {"__name__": "output_gate_example"})
    assert printed.getvalue() == fenced_after(name, heading, "text")


def test_the_readmes_share_the_examples() -> None:
    english, korean = GATE_SECTIONS.values()
    assert fenced_after("README.md", english, "python") == fenced_after(
        "README.ko.md", korean, "python"
    )
    assert support_app_block("README.md") == support_app_block("README.ko.md")
