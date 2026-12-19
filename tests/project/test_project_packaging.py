import re
import tomllib
from importlib.metadata import entry_points
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest

import workspace
from tystio.agent.cli.commands import main

REQUIRES_PACKS = pytest.mark.skipif(
    not workspace.pack_projects(Path(__file__).resolve().parents[2]),
    reason="no packs/ in this repository",
)

ROOT = Path(__file__).resolve().parents[2]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
PACKS = workspace.pack_projects(ROOT)
BOUNDED = re.compile(r"^[a-z0-9][a-z0-9-]*(\[[a-z0-9,-]+\])?>=[0-9][0-9.]*,<[0-9][0-9.]*$")
TARGETS = PROJECT["tool"]["hatch"]["build"]["targets"]
PACKS_FOLDER = ROOT / "packs"


def pyproject(project: workspace.PackProject) -> dict[str, Any]:
    loaded: dict[str, Any] = tomllib.loads(
        (project.directory / "pyproject.toml").read_text("utf-8")
    )
    return loaded


def folder(pack: workspace.PackProject) -> str:
    return pack.directory.relative_to(ROOT).as_posix()


def test_the_package_carries_the_typed_marker() -> None:
    assert files("tystio.agent").joinpath("py.typed").is_file()


def test_tystio_and_tystio_packs_stay_shared_namespace_packages() -> None:
    for tystio in workspace.tystio_roots(ROOT):
        assert not (tystio / "__init__.py").exists()
        assert not (tystio / "packs" / "__init__.py").exists()
    assert not list((ROOT / "src" / "tystio" / "packs").rglob("*.py"))


def packs_project() -> dict[str, Any]:
    loaded: dict[str, Any] = tomllib.loads((PACKS_FOLDER / "pyproject.toml").read_text("utf-8"))
    return loaded


def in_packs(pack: workspace.PackProject) -> str:
    return pack.directory.relative_to(PACKS_FOLDER).as_posix()


def test_the_core_wheel_and_sdist_take_no_pack() -> None:
    assert TARGETS["wheel"] == {"packages": ["src/tystio"]}
    assert not [item for item in TARGETS["sdist"]["only-include"] if item.startswith("packs")]


@REQUIRES_PACKS
def test_the_packs_wheel_the_editable_install_and_the_sdist_take_every_pack() -> None:
    targets = packs_project()["tool"]["hatch"]["build"]["targets"]
    wheel = targets["wheel"]
    assert wheel["packages"][0] == "_shared/src/tystio"
    assert sorted(wheel["packages"][1:]) == sorted(f"{in_packs(p)}/src/tystio" for p in PACKS)
    assert wheel["dev-mode-dirs"] == [path.removesuffix("/tystio") for path in wheel["packages"]]
    included = targets["sdist"]["only-include"]
    assert "include" not in targets["sdist"]
    assert included == [
        "README.md",
        "LICENSE",
        "pyproject.toml",
        "conftest.py",
        "test_pack_io_guard.py",
        "_shared",
        *(path.removesuffix("/src/tystio") for path in wheel["packages"][1:]),
    ]
    assert (PACKS_FOLDER / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    mypy = PROJECT["tool"]["mypy"]["mypy_path"]
    assert {"packs/_shared/src", *(f"{folder(p)}/src" for p in PACKS)} <= set(mypy)


@REQUIRES_PACKS
def test_the_repository_is_a_workspace_of_the_core_and_the_packs() -> None:
    assert PROJECT["tool"]["uv"] == {
        "workspace": {"members": ["packs"]},
        "sources": {"tystio-agent": {"workspace": True}, "tystio-packs": {"workspace": True}},
    }
    assert "tystio-packs[all]" in PROJECT["dependency-groups"]["dev"]


@REQUIRES_PACKS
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
def test_every_pack_keeps_only_tool_settings_and_ships_in_tystio_packs(
    pack: workspace.PackProject,
) -> None:
    found = pyproject(pack)
    assert set(found) == {"tool"}
    assert set(found["tool"]) <= {"pytest", "tystio"}
    assert set(found["tool"].get("tystio", {})) <= {"shared", "packs"}
    assert not (pack.directory / "LICENSE").exists()
    assert (pack.directory / "README.md").is_file()
    assert (pack.source / "__init__.py").is_file() and (pack.source / "py.typed").is_file()
    assert list(pack.tests.glob(f"test_{pack.name}_*.py"))


@REQUIRES_PACKS
def test_the_core_offers_each_pack_as_an_extra_on_tystio_packs_of_the_same_version() -> None:
    meta = PROJECT["project"]
    version = meta["version"]
    core_extras = meta["optional-dependencies"]
    for pack in PACKS:
        assert core_extras[pack.name] == [f"tystio-packs[{pack.name}]=={version}"]
    assert core_extras["all"] == [f"tystio-packs[all]=={version}"]
    assert "entry-points" not in meta
    packs = packs_project()["project"]
    assert packs["name"] == "tystio-packs" and packs["version"] == version
    assert packs["dependencies"] == [f"tystio-agent=={version}"]
    assert packs["license"] == meta["license"]
    assert packs["requires-python"] == meta["requires-python"]
    extras = packs["optional-dependencies"]
    unbounded = [
        (p.name, item) for p in PACKS for item in extras[p.name] if not BOUNDED.match(item)
    ]
    assert unbounded == [], "pack requirements are index names with a floor and a major cap"
    for pack in PACKS:
        for lower in pack.packs:
            assert set(extras[lower]) <= set(extras[pack.name]), (pack.name, lower)
    assert extras["all"] == sorted({item for p in PACKS for item in extras[p.name]})
    assert set(extras["all"]) <= set(PROJECT["dependency-groups"]["dev"])
    assert packs["entry-points"] == {
        "tystio.packs": {p.name: f"tystio.packs.{p.name}:pack" for p in PACKS}
    }


def test_the_distribution_has_no_required_dependency_and_offers_the_viewer() -> None:
    assert PROJECT["project"]["name"] == "tystio-agent"
    assert PROJECT["project"]["dependencies"] == []
    assert PROJECT["project"]["optional-dependencies"]["viewer"] == ["tystio-viewer>=0.3,<0.4"]
    assert "tystio-viewer>=0.3,<0.4" in PROJECT["dependency-groups"]["dev"]


def test_the_command_points_at_the_cli() -> None:
    commands = {point.name: point.value for point in entry_points(group="console_scripts")}
    assert commands["tystio-agent"] == "tystio.agent.cli.commands:main"


def test_the_command_prints_its_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: tystio-agent")


def test_every_install_hint_names_this_distribution() -> None:
    sources = (ROOT / "src" / "tystio" / "agent").rglob("*.py")
    hints = [
        line
        for source in sources
        for line in source.read_text(encoding="utf-8").splitlines()
        if "pip install '" in line
    ]
    assert hints
    assert all("pip install 'tystio-agent[" in hint for hint in hints)
