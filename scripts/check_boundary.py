"""Check the boundary between the standard blocks and packs (see CONTRIBUTING)."""

import ast
import importlib
import re
import sys
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from workspace import ROOT, PackProject, pack_projects

SOURCE = ROOT / "src" / "motif"
CORE = SOURCE / "agent"
CORE_TESTS = ROOT / "tests"
CORE_PACKAGE = "motif.agent"
PACKS_PACKAGE = "motif.packs"
PACK_API: dict[str, frozenset[str]] = {
    "motif.agent.app.pack": frozenset({"Pack"}),
    "motif.agent.blocks": frozenset({"date", "normalize", "pii"}),
    "motif.agent.blocks.document": frozenset(
        {"MAX_PAGES", "MAX_PAGE_CHARS", "ParseRequest", "ParserProvider", "Parsing"}
    ),
    "motif.agent.blocks.normalize": frozenset({"NormalizeStep", "STEPS"}),
    "motif.agent.blocks.pii": frozenset({"DEFAULT_PATTERNS", "Patterns"}),
    "motif.agent.bridge": frozenset({"http"}),
    "motif.agent.bridge.transport": frozenset(
        {"CredentialTransport", "EnvironmentTransport", "ResponseTooLarge", "UpstreamError"}
    ),
    "motif.agent.contracts": frozenset(
        {"Money", "ParsedNumber", "ParsedPeriod", "ParsedQuantity", "Validation"}
    ),
    "motif.agent.contracts.number": frozenset(
        {"MAX_DIGITS", "PRECISION", "WINDOW", "convert", "normalize", "search"}
    ),
    "motif.agent.core.checks": frozenset({"is_count", "require_count", "require_flag"}),
    "motif.agent.core.digest": frozenset({"strict_json"}),
    "motif.agent.core.values": frozenset({"json_object", "json_value"}),
    "motif.agent.sdk": frozenset(
        {"Context", "Diagnostic", "Snapshot", "Verdict", "VerificationCalls", "VerificationResult"}
    ),
    "motif.agent.sdk.errors": frozenset({"install_hint"}),
    "motif.agent.sdk.profile": frozenset({"Profile"}),
}
PACK_API_RULE = "a pack imports from the core only the names in PACK_API (see CONTRIBUTING)"
PACK_TEST_MODULES = frozenset(
    {"motif.agent", "motif.agent.app.pack", "motif.agent.sdk", "motif.agent.sdk.testing"}
)
PACK_TEST_RULE = (
    "pack tests import from the core the names in PACK_API, the app API in motif.agent, "
    "motif.agent.sdk, motif.agent.sdk.testing and motif.agent.app.pack, or a standard block"
)
DYNAMIC_IMPORTS = frozenset({"__import__", "import_module"})
LAYERS = {
    "language": 1,
    "locale": 2,
    "format": 3,
    "protocol": 3,
    "integration": 4,
    "domain": 5,
    "governance": 6,
}
MONEY = frozenset({"motif.agent.contracts.Money", "motif.agent.contracts.money.Money"})
LAYER_RULE = "a pack imports only lower-layer packs that its pyproject lists in [tool.motif] packs"
CORE_LAYERS = {
    "core": 0,
    "contracts": 1,
    "sdk": 1,
    "blocks": 2,
    "bridge": 2,
    "ext": 2,
    "devtools": 3,
    "recipes": 3,
    "app": 4,
    "cli": 5,
}
CORE_LAYER_RULE = (
    "a part of motif.agent imports only lower parts: "
    "core < contracts, sdk < blocks, bridge, ext < devtools, recipes < app < cli"
)
SCRIPT = re.compile(
    "["
    "\u1100-\u11ff"
    "\u3040-\u30ff"
    "\u3130-\u318f"
    "\u3400-\u4dbf"
    "\u4e00-\u9fff"
    "\ua960-\ua97f"
    "\uac00-\ud7a3"
    "\ud7b0-\ud7ff"
    "\uf900-\ufaff"
    "\uff66-\uffdc"
    "\U00020000-\U0003134f"
    "]"
)
CALLING_CODE = re.compile(r"(?<![\w+])\\?\+[1-9][0-9]{0,2}(?![0-9])")


@dataclass(frozen=True)
class Allowed:
    reason: str


ALLOWED: dict[str, Allowed] = {}
ALLOWED_UPWARD: dict[tuple[str, str], Allowed] = {}
ALLOWED_TESTS: dict[str, Allowed] = {
    "tests/project/test_project_public_surface.py": Allowed(
        "records the public surface of every pack installed in the workspace"
    ),
}


def relative(path: Path) -> str:
    base = SOURCE if path.is_relative_to(SOURCE) else ROOT
    return path.relative_to(base).as_posix()


def modules(tree: Path) -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(tree.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported(module: ast.Module) -> Iterator[tuple[int, str]]:
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}"


def core_names(module: ast.Module) -> Iterator[tuple[int, str, str | None]]:
    """Each core import as its line, module and the name taken from it (None for a module)."""
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if in_core(alias.name):
                    yield node.lineno, alias.name, None
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if in_core(node.module):
                for alias in node.names:
                    yield node.lineno, node.module, alias.name


def block_module(name: str) -> bool:
    parts = name.split(".")
    return parts[:3] == ["motif", "agent", "blocks"] and len(parts) <= 4


def in_pack_api(module: str, name: str | None) -> bool:
    if name is None:
        return module in PACK_API
    return name in PACK_API.get(module, frozenset())


def pack_api_problems(
    path: Path, module: ast.Module, pack: str, used: set[tuple[str, str]], *, tests: bool
) -> Iterator[str]:
    where = relative(path)
    for line, source, name in core_names(module):
        if in_pack_api(source, name):
            if name is not None:
                used.add((source, name))
            continue
        if tests and (source in PACK_TEST_MODULES or block_module(source)):
            continue
        target = source if name is None else f"{source}.{name}"
        rule = PACK_TEST_RULE if tests else PACK_API_RULE
        yield f"{where}:{line}: pack {pack} imports {target}; {rule}"


def import_problems(
    path: Path, module: ast.Module, pack: str | None, *, allowed: frozenset[str] = frozenset()
) -> Iterator[str]:
    where = relative(path)
    for line, name in imported(module):
        parts = name.split(".")
        if pack is None and parts[:2] == ["motif", "packs"]:
            yield f"{where}:{line}: the standard blocks import the pack module {name}"
        if pack is None:
            continue
        if parts[:2] == ["motif", "agent"] and any(part.startswith("_") for part in parts):
            yield f"{where}:{line}: pack {pack} imports the internal path {name}"
        if parts[:2] == ["motif", "packs"] and len(parts) > 2 and parts[2] != pack:
            if parts[2] not in allowed:
                yield f"{where}:{line}: pack {pack} imports {name}; {LAYER_RULE}"


def part_of(path: Path) -> str | None:
    parts = path.relative_to(CORE).parts
    return parts[0] if len(parts) > 1 else None


def layer_problems(path: Path, module: ast.Module, used: set[tuple[str, str]]) -> Iterator[str]:
    part = part_of(path)
    if part is None:
        return
    if part not in CORE_LAYERS:
        yield f"{relative(path)}: {part} has no layer; add it to CORE_LAYERS"
        return
    for line, name in imported(module):
        parts = name.split(".")
        if parts[:2] != ["motif", "agent"] or len(parts) < 3 or parts[2] == part:
            continue
        target = parts[2]
        if CORE_LAYERS.get(target, -1) < CORE_LAYERS[part]:
            continue
        key = (relative(path), ".".join(parts[:4]))
        if key in ALLOWED_UPWARD:
            used.add(key)
            continue
        yield f"{relative(path)}:{line}: {part} imports {name}; {CORE_LAYER_RULE}"


def test_problems(path: Path, module: ast.Module) -> Iterator[str]:
    where = relative(path)
    for line, name in imported(module):
        if name.split(".")[:2] == ["motif", "packs"]:
            yield (
                f"{where}:{line}: a core test imports the pack module {name}; "
                "test packs in their own tests"
            )
    yield from dynamic_problems(path, module)


def pack_test_problems(
    path: Path, module: ast.Module, pack: str, *, allowed: frozenset[str] = frozenset()
) -> Iterator[str]:
    where = relative(path)
    for line, name in imported(module):
        parts = name.split(".")
        if parts[:2] == ["motif", "packs"] and len(parts) > 2 and parts[2] not in {pack, *allowed}:
            yield (
                f"{where}:{line}: the tests of pack {pack} import another pack, {name}; "
                "each pack is tested with only the core installed"
            )


def lower_layers(project: PackProject, projects: Sequence[PackProject]) -> frozenset[str]:
    rank = LAYERS.get(project.group, 0)
    declared = frozenset(project.packs)
    return frozenset(
        other.name
        for other in projects
        if LAYERS.get(other.group, rank) < rank and other.name in declared
    )


def declared_problems(project: PackProject, projects: Sequence[PackProject]) -> Iterator[str]:
    allowed = lower_layers(project, projects)
    for name in project.packs:
        if name not in allowed:
            yield (
                f"packs/{project.group}/{project.name}/pyproject.toml: [tool.motif] packs lists "
                f"{name!r}, which is not a lower-layer pack"
            )


def locale_problems(path: Path, module: ast.Module) -> Iterator[str]:
    for line, name in imported(module):
        if name in MONEY:
            yield (
                f"{relative(path)}:{line}: a locale pack identifies and writes things; "
                "amounts of money belong in a domain pack"
            )


def core_test_problems() -> list[str]:
    found: list[str] = []
    listed: set[str] = set()
    for path, module in modules(CORE_TESTS):
        reported = list(test_problems(path, module))
        if relative(path) in ALLOWED_TESTS:
            listed.add(relative(path))
            if not reported:
                found.append(f"{relative(path)}: is allowed but has nothing left to allow")
            continue
        found += reported
    missing = sorted(set(ALLOWED_TESTS) - listed)
    return found + [f"{where}: is allowed but does not exist" for where in missing]


def loaded(name: str) -> ModuleType | None:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def exports(name: str) -> frozenset[str] | None:
    module = loaded(name)
    names = None if module is None else getattr(module, "__all__", None)
    return None if names is None else frozenset(names)


def in_core(name: str) -> bool:
    return name == CORE_PACKAGE or name.startswith(f"{CORE_PACKAGE}.")


def public_problems(path: Path, module: ast.Module, pack: str) -> Iterator[str]:
    where = relative(path)
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if in_core(alias.name) and exports(alias.name) is None:
                    yield (
                        f"{where}:{node.lineno}: pack {pack} imports {alias.name}, "
                        "a module without __all__"
                    )
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if not in_core(node.module):
                continue
            names = exports(node.module)
            for alias in node.names:
                if names is not None and alias.name in names:
                    continue
                if exports(f"{node.module}.{alias.name}") is not None:
                    continue
                yield (
                    f"{where}:{node.lineno}: pack {pack} imports {node.module}.{alias.name}, "
                    f"which is not in the __all__ of {node.module}"
                )


def target_of(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr) and node.values:
        first = node.values[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    return None


def dynamic_problems(path: Path, module: ast.Module) -> Iterator[str]:
    for node in ast.walk(module):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        function = getattr(node.func, "id", getattr(node.func, "attr", None))
        target = target_of(node.args[0])
        if function not in DYNAMIC_IMPORTS or target is None:
            continue
        if target == PACKS_PACKAGE or target.startswith(f"{PACKS_PACKAGE}."):
            yield (
                f"{relative(path)}:{node.lineno}: the standard blocks import the pack module "
                f"{target} at run time"
            )


def docstrings(module: ast.Module) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(module):
        if (
            isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
        ):
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def literal_problems(path: Path, module: ast.Module) -> Iterator[str]:
    skipped = docstrings(module)
    found: dict[int, str] = {}
    for node in ast.walk(module):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in skipped or node.lineno in found:
            continue
        if SCRIPT.search(node.value):
            found[node.lineno] = "a string holds Hangul, Han or kana"
        elif CALLING_CODE.search(unicodedata.normalize("NFKC", node.value)):
            found[node.lineno] = "a string holds a country calling code"
    for line, problem in sorted(found.items()):
        yield f"{relative(path)}:{line}: {problem}"


def problems() -> list[str]:
    found: list[str] = []
    listed: set[str] = set()
    upward: set[tuple[str, str]] = set()
    for path, module in modules(CORE):
        found += import_problems(path, module, None)
        found += layer_problems(path, module, upward)
        found += dynamic_problems(path, module)
        literals = list(literal_problems(path, module))
        if relative(path) in ALLOWED:
            listed.add(relative(path))
            if not literals:
                found.append(f"{relative(path)}: is allowed but has nothing left to allow")
            continue
        found += literals
    found += [f"{where}: is allowed but does not exist" for where in sorted(set(ALLOWED) - listed)]
    found += [
        f"{where}: may import {target} but no longer does"
        for where, target in sorted(set(ALLOWED_UPWARD) - upward)
    ]
    found += core_test_problems()
    if any((SOURCE / "packs").rglob("*.py")):
        found.append("packs: the core holds no pack; a pack lives in packs/<group>/<pack>/")
    projects = pack_projects(ROOT)
    used: set[tuple[str, str]] = set()
    for project in projects:
        allowed = lower_layers(project, projects)
        found += declared_problems(project, projects)
        for path, module in modules(project.source):
            found += import_problems(path, module, project.name, allowed=allowed)
            found += public_problems(path, module, project.name)
            found += pack_api_problems(path, module, project.name, used, tests=False)
            if project.group == "locale":
                found += locale_problems(path, module)
        for path, module in modules(project.tests):
            found += pack_test_problems(path, module, project.name, allowed=allowed)
            found += pack_api_problems(path, module, project.name, used, tests=True)
    found += [
        f"PACK_API: {module}.{name} is allowed but no pack imports it"
        for module, names in sorted(PACK_API.items())
        for name in sorted(names)
        if (module, name) not in used
    ]
    return found


def main() -> int:
    failures = problems()
    if not failures:
        print("ok  the standard blocks import no pack and hold no language or country data")
        print("ok  core tests import no pack; packs import only lower layers they depend on")
        print("ok  packs import from the core only the names in PACK_API")
        print("ok  each part of motif.agent imports only lower parts")
        for where, allowed in {**ALLOWED, **ALLOWED_TESTS}.items():
            print(f"    allowed: {where}: {allowed.reason}")
        for (where, target), allowed in ALLOWED_UPWARD.items():
            print(f"    allowed: {where} -> {target}: {allowed.reason}")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
