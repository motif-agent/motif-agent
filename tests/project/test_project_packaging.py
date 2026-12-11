import json
import subprocess
import sys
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
PACKS = workspace.pack_projects(ROOT)
OWN_DEPENDENCIES = {"pdf": ["pypdf[crypto]>=7.3.1,<8"]}
TARGETS = PROJECT["tool"]["hatch"]["build"]["targets"]


def own_dependencies(pack: workspace.PackProject) -> list[str]:
    return OWN_DEPENDENCIES.get(pack.name, ["httpx2>=2,<3"] if pack.group == "integration" else [])


def pyproject(project: workspace.PackProject) -> dict[str, Any]:
    loaded: dict[str, Any] = tomllib.loads(
        (project.directory / "pyproject.toml").read_text("utf-8")
    )
    return loaded


def folder(pack: workspace.PackProject) -> str:
    return pack.directory.relative_to(ROOT).as_posix()


def test_the_package_carries_the_typed_marker() -> None:
    assert files("motif.agent").joinpath("py.typed").is_file()


def test_motif_and_motif_packs_stay_shared_namespace_packages() -> None:
    for motif in workspace.motif_roots(ROOT):
        assert not (motif / "__init__.py").exists()
        assert not (motif / "packs" / "__init__.py").exists()
    assert not list((ROOT / "src" / "motif" / "packs").rglob("*.py"))


def test_the_wheel_the_editable_install_and_the_sdist_take_every_pack() -> None:
    wheel = TARGETS["wheel"]
    assert wheel["packages"][:2] == ["src/motif", "packs/_shared/src/motif"]
    assert sorted(wheel["packages"][2:]) == sorted(f"{folder(p)}/src/motif" for p in PACKS)
    assert wheel["dev-mode-dirs"] == [path.removesuffix("/motif") for path in wheel["packages"]]
    included = TARGETS["sdist"]["only-include"]
    assert "include" not in TARGETS["sdist"]
    assert [item for item in included if item.startswith("packs/")] == [
        "packs/_shared",
        *(path.removesuffix("/src/motif") for path in wheel["packages"][2:]),
    ]
    mypy = PROJECT["tool"]["mypy"]["mypy_path"]
    assert {"packs/_shared/src", *(f"{folder(p)}/src" for p in PACKS)} <= set(mypy)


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
def test_every_pack_keeps_only_tool_settings_and_ships_in_the_core(
    pack: workspace.PackProject,
) -> None:
    found = pyproject(pack)
    assert set(found) == {"tool"}
    assert set(found["tool"]) <= {"pytest", "motif"}
    assert set(found["tool"].get("motif", {})) <= {"shared", "packs"}
    assert not (pack.directory / "LICENSE").exists()
    assert (pack.directory / "README.md").is_file()
    assert (pack.source / "__init__.py").is_file() and (pack.source / "py.typed").is_file()
    assert list(pack.tests.glob(f"test_{pack.name}_*.py"))


def test_the_core_offers_each_pack_as_an_extra_of_its_own_dependencies() -> None:
    meta = PROJECT["project"]
    extras = meta["optional-dependencies"]
    assert {p.name: extras[p.name] for p in PACKS} == {p.name: own_dependencies(p) for p in PACKS}
    for pack in PACKS:
        for lower in pack.packs:
            assert set(extras[lower]) <= set(extras[pack.name]), (pack.name, lower)
    assert extras["all"] == sorted({item for p in PACKS for item in extras[p.name]})
    assert set(extras["all"]) <= set(PROJECT["dependency-groups"]["dev"])
    assert meta["entry-points"] == {
        "motif.packs": {p.name: f"motif.packs.{p.name}:pack" for p in PACKS}
    }
    assert "workspace" not in PROJECT["tool"]["uv"]
    assert set(PROJECT["tool"]["uv"]["sources"]) == {"motif-viewer"}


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


IMPORT_EACH = """
import importlib, json, sys
found = {}
for name in sys.argv[1:]:
    for loaded in [m for m in sys.modules if m == "motif" or m.startswith("motif.")]:
        del sys.modules[loaded]
    try:
        importlib.import_module(name)
    except Exception as error:
        found[name] = f"{type(error).__name__}: {error}"
    else:
        found[name] = "motif.agent.app" in sys.modules
print(json.dumps(found))
"""


def pack_modules(pack: workspace.PackProject) -> dict[str, bool]:
    """Each module of the pack, and whether it registers on the Pack and so may load the app."""
    found: dict[str, bool] = {}
    for path in sorted(pack.source.rglob("*.py")):
        parts = path.relative_to(pack.motif.parent).with_suffix("").parts
        name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        source = path.read_text(encoding="utf-8")
        registering = f"motif.packs.{pack.name}._pack import" in source
        found[name] = path.stem in {"_pack", "_blocks"} or registering
    return found


@pytest.mark.parametrize("pack", PACKS, ids=lambda pack: pack.name)
def test_each_pack_module_imports_alone_and_only_registration_loads_the_app(
    pack: workspace.PackProject,
) -> None:
    modules = pack_modules(pack)
    command = [sys.executable, "-c", IMPORT_EACH, *modules]
    found = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
    assert {name: result for name, result in found.items() if isinstance(result, str)} == {}
    assert [name for name, app in found.items() if app and not modules[name]] == []
    assert found[f"motif.packs.{pack.name}"] is False
