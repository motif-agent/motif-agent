import contextlib
import io
from pathlib import Path

import pytest

from tystio.agent.sdk import Runtime, SecurityPosture

ROOT = Path(__file__).resolve().parents[2]
READMES = {"README.md": "## Quick Start", "README.ko.md": "## Quick Start"}


def fenced(name: str, language: str) -> str:
    readme = (ROOT / name).read_text(encoding="utf-8")
    section = readme[readme.index(READMES[name]) :]
    fence = f"```{language}\n"
    start = section.index(fence) + len(fence)
    return section[start : section.index("```", start)]


def readme_quick_start(name: str) -> str:
    return fenced(name, "python")


@pytest.mark.parametrize("name", READMES)
def test_the_readme_quick_start_runs_and_releases(name: str) -> None:
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        exec(compile(readme_quick_start(name), name, "exec"), {"__name__": "quick_start"})
    assert printed.getvalue() == fenced(name, "text")


def test_the_readmes_share_one_quick_start() -> None:
    assert readme_quick_start("README.md") == readme_quick_start("README.ko.md")


def test_the_development_entry_reports_the_development_posture() -> None:
    runtime = Runtime.development(models={})
    assert runtime.security_report().posture is SecurityPosture.DEVELOPMENT
