import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
SECTION = re.compile(
    r"^## \[(?P<name>[^\]]+\.py)\]\([^)]*\): .*?```text\n(?P<output>.*?)```", re.M | re.S
)
GUIDES = ("README.md", "README.ko.md")


def documented(guide: str) -> dict[str, str]:
    text = (EXAMPLES / guide).read_text(encoding="utf-8")
    return {match["name"]: match["output"] for match in SECTION.finditer(text)}


def scripts() -> list[str]:
    return sorted(path.name for path in EXAMPLES.glob("*.py"))


@pytest.mark.parametrize("guide", GUIDES)
def test_every_example_is_documented_once(guide: str) -> None:
    assert sorted(documented(guide)) == scripts()


@pytest.mark.parametrize("name", scripts())
def test_an_example_prints_what_its_guide_shows(name: str) -> None:
    ran = subprocess.run(
        [sys.executable, "-I", str(EXAMPLES / name)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    for guide in GUIDES:
        assert ran.stdout == documented(guide)[name], guide
