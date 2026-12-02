import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
READMES = ("README.md", "README.ko.md")
ASSET_URL = re.compile(
    r"raw\.githubusercontent\.com/motif-agent/motif-agent/main/(\.github/assets/[\w.-]+)"
)


def asset_paths(name: str) -> list[Path]:
    readme = (ROOT / name).read_text(encoding="utf-8")
    return [ROOT / match for match in ASSET_URL.findall(readme)]


@pytest.mark.parametrize("name", READMES)
def test_readme_images_exist(name: str) -> None:
    paths = asset_paths(name)
    assert paths
    assert all(path.is_file() for path in paths)


@pytest.mark.parametrize("name", READMES)
def test_readme_architecture_is_a_standalone_text_svg(name: str) -> None:
    architecture = [path for path in asset_paths(name) if "architecture" in path.name]
    assert len(architecture) == 2
    for path in architecture:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        names = {element.tag.rsplit("}", 1)[-1] for element in root.iter()}
        assert "text" in names and "path" in names
        assert not names & {"script", "image", "foreignObject"}


def test_the_readmes_share_the_architecture_layout() -> None:
    english, korean = (len(asset_paths(name)) for name in READMES)
    assert english == korean
