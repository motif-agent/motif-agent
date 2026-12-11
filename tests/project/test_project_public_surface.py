import importlib
import inspect
import json
import os
import pkgutil
import types
import typing
from pathlib import Path
from typing import Any

import pytest

import motif.agent
import motif.packs
from motif.agent.app.pack import Pack
from motif.agent.sdk import Profile
from motif.agent.sdk.agents.nodes import node_spec_of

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


def pack_shape(pack: Pack) -> list[str]:
    declared = pack.declarations
    tools = [".".join(d.registered.route[1:]) for d in declared.tools]
    blocks = [getattr(node_spec_of(b), "role", None) or b.__name__ for b in declared.blocks]
    agents = [getattr(node_spec_of(a), "name", None) or a.__name__ for a in declared.agents]
    return sorted(
        [
            f"group:{pack.group}",
            *(f"tool:{name}" for name in tools),
            *(f"block:{name}" for name in blocks),
            *(f"check:{c.dimension_id}/{c.verifier_id}" for c in declared.checks),
            *(f"agent:{name}" for name in agents),
        ]
    )


def shape_of(target: object) -> list[str] | str:
    if isinstance(target, Pack):
        return pack_shape(target)
    if isinstance(target, Profile):
        return sorted(f"setting:{name}" for name in target.settings)
    if isinstance(target, types.UnionType):
        # Why: Python 3.14 merged types.UnionType into typing.Union, so the type's name differs.
        return "UnionType"
    if typing.get_origin(target) is not None:
        # Why: a generic alias such as tuple[...] has a different signature on each Python version.
        return "GenericAlias"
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


def test_a_new_pack_tool_or_profile_setting_changes_the_recorded_shape() -> None:
    from motif.agent.blocks import pii

    probe = Pack("probe", group="domain")
    before = shape_of(probe)

    @probe.tool(name="value.validate")
    async def validate(text: str) -> bool:
        return bool(text)

    assert before == ["group:domain"]
    assert shape_of(probe) == ["group:domain", "tool:probe.value.validate"]
    assert shape_of(Profile("probe", {pii.patterns: {"x": ("x",)}})) == ["setting:pii.patterns"]
