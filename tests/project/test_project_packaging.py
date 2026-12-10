import tomllib
from importlib.metadata import entry_points
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest

import workspace
from motif.agent.cli.commands import main

ROOT = Path(__file__).resolve().parents[2]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
VERSION = PROJECT["project"]["version"]
PACKS = workspace.pack_projects(ROOT)
OWN_DEPENDENCIES = {"pdf": ["pypdf[crypto]>=7.3.1,<8"]}


def pyproject(project: workspace.PackProject) -> dict[str, Any]:
    loaded: dict[str, Any] = tomllib.loads(
        (project.directory / "pyproject.toml").read_text("utf-8")
    )
    return loaded


def test_the_package_carries_the_typed_marker() -> None:
    assert files("motif.agent").joinpath("py.typed").is_file()


def test_motif_and_motif_packs_stay_shared_namespace_packages() -> None:
    for motif in workspace.motif_roots(ROOT):
        assert not (motif / "__init__.py").exists()
        assert not (motif / "packs" / "__init__.py").exists()
    wheel = PROJECT["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["src/motif"]
    assert not list((ROOT / "src" / "motif" / "packs").rglob("*.py"))


def test_the_workspace_holds_the_packs_in_their_groups() -> None:
    assert [(pack.group, pack.name) for pack in PACKS] == [
        ("domain", "finance"),
        ("format", "docx"),
        ("format", "hwpx"),
        ("format", "pdf"),
        ("format", "pptx"),
        ("format", "xlsx"),
        ("governance", "antimoneylaundering"),
        ("governance", "privacy"),
        ("integration", "business"),
        ("integration", "dart"),
        ("integration", "ecos"),
        ("integration", "kosis"),
        ("language", "en"),
        ("language", "ja"),
        ("language", "ko"),
        ("language", "zh"),
        ("locale", "cn"),
        ("locale", "jp"),
        ("locale", "kr"),
        ("locale", "us"),
        ("protocol", "iso20022"),
    ]


@pytest.mark.parametrize("pack", PACKS, ids=lambda pack: pack.name)
def test_every_pack_is_a_distribution_of_the_core_version(pack: workspace.PackProject) -> None:
    found = pyproject(pack)
    meta = found["project"]
    extra = OWN_DEPENDENCIES.get(pack.name, ["httpx2>=2,<3"] if pack.group == "integration" else [])
    assert meta["name"] == f"motif-pack-{pack.name}"
    assert meta["version"] == VERSION
    assert meta["description"]
    assert meta["license"] == "Apache-2.0"
    assert meta["requires-python"] == PROJECT["project"]["requires-python"]
    assert meta["dependencies"] == [f"motif-agent=={VERSION}", *extra]
    assert meta["entry-points"] == {"motif.packs": {pack.name: f"motif.packs.{pack.name}:pack"}}
    targets = found["tool"]["hatch"]["build"]["targets"]
    assert targets["wheel"]["packages"] == ["src/motif"]
    assert "tests" in targets["sdist"]["include"]
    assert (pack.directory / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert (pack.directory / "README.md").is_file()
    assert (pack.source / "__init__.py").is_file() and (pack.source / "py.typed").is_file()
    assert list(pack.tests.glob(f"test_{pack.name}_*.py"))


def test_the_core_offers_each_pack_as_an_extra_and_all_of_them() -> None:
    extras = PROJECT["project"]["optional-dependencies"]
    pins = {pack.name: f"motif-pack-{pack.name}=={VERSION}" for pack in PACKS}
    assert {name: extras[name] for name in pins} == {name: [pin] for name, pin in pins.items()}
    assert sorted(extras["all"]) == sorted(pins.values())
    assert "entry-points" not in PROJECT["project"]
    uv = PROJECT["tool"]["uv"]
    assert uv["workspace"] == {"members": ["packs/*/*"], "exclude": ["packs/_shared/*"]}
    for pack in PACKS:
        assert uv["sources"][f"motif-pack-{pack.name}"] == {"workspace": True}
        assert f"motif-pack-{pack.name}" in PROJECT["dependency-groups"]["dev"]
        assert f"packs/{pack.group}/{pack.name}/src" in PROJECT["tool"]["mypy"]["mypy_path"]


def test_the_distribution_depends_only_on_the_viewer() -> None:
    assert PROJECT["project"]["name"] == "motif-agent"
    assert PROJECT["project"]["dependencies"] == ["motif-viewer>=0.2,<0.3"]


def test_the_command_points_at_the_cli() -> None:
    commands = {point.name: point.value for point in entry_points(group="console_scripts")}
    assert commands["motif-agent"] == "motif.agent.cli.commands:main"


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
