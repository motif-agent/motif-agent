import enum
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

from tystio.agent._surface import EXTENSION, PUBLIC, supported
from tystio.agent.app.pack import Pack
from tystio.agent.sdk import Profile
from tystio.agent.sdk.agents.nodes import node_spec_of

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOTS = {
    "tystio.agent": (
        ROOT / "src" / "tystio" / "agent",
        Path(__file__).with_name("public_surface.json"),
    ),
    "tystio.packs": (ROOT / "packs", ROOT / "packs" / "_shared" / "tests" / "public_surface.json"),
}
UPDATE_VARIABLE = "TYSTIO_UPDATE_PUBLIC_SURFACE"
SKIPPED_MODULES = ("__main__",)
TYSTIO_MODULES = ("tystio.agent", "tystio.packs")


def snapshots() -> dict[str, Path]:
    """The namespaces whose source is in this repository, each with its own snapshot."""
    return {space: path for space, (source, path) in SNAPSHOTS.items() if source.is_dir()}


def public_modules(space: str) -> dict[str, Any]:
    found: dict[str, Any] = {}
    namespace = importlib.import_module(space)
    for info in pkgutil.walk_packages(namespace.__path__, f"{space}."):
        if info.name.rsplit(".", 1)[-1] in SKIPPED_MODULES:
            continue
        try:
            module = importlib.import_module(info.name)
        except ImportError:
            continue
        if hasattr(module, "__all__") and (space != "tystio.agent" or supported(info.name)):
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
    parameters = parameters_of(target)
    if isinstance(target, type):
        return [*parameters, *members_of(target)] if isinstance(parameters, list) else parameters
    return parameters


def parameters_of(target: Any) -> list[str] | str:
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return "callable"
    return [
        f"{parameter.name}:{parameter.kind.name.lower()}"
        + ("=" if parameter.default is not inspect.Parameter.empty else "")
        for parameter in signature.parameters.values()
    ]


def member_kind(owner: type, name: str, declared: object) -> str:
    if isinstance(declared, property):
        return "property"
    if isinstance(declared, (classmethod, staticmethod)):
        kind = type(declared).__name__
        return f"{kind}({','.join(parameters_of(getattr(owner, name)))})"
    if inspect.isfunction(declared):
        return f"method({','.join(parameters_of(declared))})"
    if isinstance(owner, type) and issubclass(owner, enum.Enum) and name in owner.__members__:
        return "member"
    return type(declared).__name__


def members_of(cls: type) -> list[str]:
    """Each public attribute a tystio class declares or inherits from another tystio class."""
    found: dict[str, str] = {}
    for owner in reversed(cls.__mro__):
        if not owner.__module__.startswith(TYSTIO_MODULES):
            continue
        for name, declared in vars(owner).items():
            if not name.startswith("_"):
                found[name] = member_kind(owner, name, declared)
    return [f".{name}:{kind}" for name, kind in sorted(found.items())]


def surface_of(module: Any) -> dict[str, list[str] | str]:
    return {name: shape_of(getattr(module, name)) for name in sorted(module.__all__)}


def recorded(space: str | None = None) -> dict[str, dict[str, list[str] | str]]:
    loaded: dict[str, dict[str, list[str] | str]] = {}
    for name, path in snapshots().items():
        if space in (None, name):
            loaded |= json.loads(path.read_text("utf-8"))
    return loaded


def test_update_the_snapshot_when_asked() -> None:
    if os.environ.get(UPDATE_VARIABLE) != "1":
        pytest.skip(f"set {UPDATE_VARIABLE}=1 to rewrite the snapshots")
    for space, path in snapshots().items():
        modules = sorted(public_modules(space).items())
        current = {name: surface_of(module) for name, module in modules}
        path.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n", "utf-8")


@pytest.mark.parametrize("space", sorted(snapshots()))
def test_every_public_module_is_in_the_snapshot_of_its_namespace(space: str) -> None:
    unrecorded = sorted(set(public_modules(space)) - set(recorded(space)))
    assert unrecorded == [], f"new public modules; rerun with {UPDATE_VARIABLE}=1"
    assert all(name.startswith(f"{space}.") for name in recorded(space))


def test_every_named_contract_module_exists_and_publishes_names() -> None:
    for name in sorted(PUBLIC | EXTENSION):
        assert hasattr(importlib.import_module(name), "__all__"), name


def test_internal_modules_are_not_fixed_by_the_snapshot() -> None:
    assert "tystio.agent.sdk.execution.runtime" not in recorded("tystio.agent")
    assert "tystio.agent.sdk.security.config" in recorded("tystio.agent")
    assert all(supported(name) for name in recorded("tystio.agent"))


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
    from tystio.agent.blocks import pii

    probe = Pack("probe", group="domain")
    before = shape_of(probe)

    @probe.tool(name="value.validate")
    async def validate(text: str) -> bool:
        return bool(text)

    assert before == ["group:domain"]
    assert shape_of(probe) == ["group:domain", "tool:probe.value.validate"]
    assert shape_of(Profile("probe", {pii.patterns: {"x": ("x",)}})) == ["setting:pii.patterns"]
