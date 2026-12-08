import importlib
import inspect
import json
import os
import pkgutil
from pathlib import Path
from typing import Any

import pytest

import motif.agent
import motif.packs

SNAPSHOT = Path(__file__).with_name("public_surface.json")
UPDATE_VARIABLE = "MOTIF_UPDATE_PUBLIC_SURFACE"
SKIPPED_MODULES = ("__main__",)


def public_modules() -> dict[str, Any]:
    found: dict[str, Any] = {}
    infos = [
        *pkgutil.walk_packages(motif.agent.__path__, "motif.agent."),
        *pkgutil.walk_packages(motif.packs.__path__, "motif.packs."),
    ]
    for info in infos:
        if info.name.rsplit(".", 1)[-1] in SKIPPED_MODULES:
            continue
        try:
            module = importlib.import_module(info.name)
        except ImportError:
            continue
        if hasattr(module, "__all__"):
            found[info.name] = module
    return found


def shape_of(target: object) -> list[str] | str:
    if not callable(target):
        return type(target).__name__
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return "callable"
    return [
        f"{parameter.name}:{parameter.kind.name.lower()}"
        + ("=" if parameter.default is not inspect.Parameter.empty else "")
        for parameter in signature.parameters.values()
    ]


def surface_of(module: Any) -> dict[str, list[str] | str]:
    return {name: shape_of(getattr(module, name)) for name in sorted(module.__all__)}


def recorded() -> dict[str, dict[str, list[str] | str]]:
    loaded: dict[str, dict[str, list[str] | str]] = json.loads(SNAPSHOT.read_text("utf-8"))
    return loaded


def test_update_the_snapshot_when_asked() -> None:
    if os.environ.get(UPDATE_VARIABLE) != "1":
        pytest.skip(f"set {UPDATE_VARIABLE}=1 to rewrite {SNAPSHOT.name}")
    current = {name: surface_of(module) for name, module in sorted(public_modules().items())}
    SNAPSHOT.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n", "utf-8")


def test_every_public_module_is_in_the_snapshot() -> None:
    unrecorded = sorted(set(public_modules()) - set(recorded()))
    assert unrecorded == [], f"new public modules; rerun with {UPDATE_VARIABLE}=1"


@pytest.mark.parametrize("module_name", sorted(recorded()))
def test_the_published_names_and_parameters_are_fixed(module_name: str) -> None:
    try:
        module = importlib.import_module(module_name)
    except ImportError as missing:
        pytest.skip(f"{module_name}: optional dependency is not installed: {missing}")
    expected = recorded()[module_name]
    current = surface_of(module)
    removed = sorted(set(expected) - set(current))
    added = sorted(set(current) - set(expected))
    changed = sorted(
        name for name in set(expected) & set(current) if expected[name] != current[name]
    )
    assert (removed, added, changed) == ([], [], []), (
        f"{module_name}: removed {removed}, added {added}, changed "
        f"{[(name, expected[name], current[name]) for name in changed]}; "
        f"a deliberate change is recorded with {UPDATE_VARIABLE}=1"
    )
