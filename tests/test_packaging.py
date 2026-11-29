import tomllib
from importlib.metadata import entry_points
from importlib.resources import files
from pathlib import Path

import pytest

from motif.agent.devtools.cli import main

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_the_package_carries_the_typed_marker() -> None:
    assert files("motif.agent").joinpath("py.typed").is_file()


def test_motif_stays_a_shared_namespace_package() -> None:
    assert not (ROOT / "src" / "motif" / "__init__.py").exists()
    wheel = PROJECT["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["src/motif"]


def test_the_distribution_depends_only_on_the_viewer() -> None:
    assert PROJECT["project"]["name"] == "motif-agent"
    assert PROJECT["project"]["dependencies"] == ["motif-viewer>=0.1,<0.2"]


def test_the_command_points_at_the_devtools_cli() -> None:
    commands = {point.name: point.value for point in entry_points(group="console_scripts")}
    assert commands["motif-agent"] == "motif.agent.devtools.cli:main"


def test_the_command_prints_its_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: motif-agent")


def test_every_install_hint_names_this_distribution() -> None:
    sources = (ROOT / "src" / "motif" / "agent").rglob("*.py")
    hints = [
        line
        for source in sources
        for line in source.read_text(encoding="utf-8").splitlines()
        if "pip install '" in line
    ]
    assert hints
    assert all("pip install 'motif-agent[" in hint for hint in hints)
