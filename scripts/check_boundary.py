"""Check the boundary between the standard blocks and packs (see CONTRIBUTING)."""

import ast
import importlib
import importlib.util
import re
import sys
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from workspace import ROOT, SHARED_SOURCE, PackProject, pack_projects

SOURCE = ROOT / "src" / "motif"
CORE = SOURCE / "agent"
CORE_TESTS = ROOT / "tests"
CORE_PACKAGE = "motif.agent"
PACKS_PACKAGE = "motif.packs"
SHARED_PACK = frozenset({"_shared"})
PACK_PARTS = frozenset({"contracts", "sdk", "blocks", "bridge"})
PACK_NAMES = frozenset({("motif.agent.app.pack", "Pack")})
PACK_TEST_MODULES = frozenset({"motif.agent", "motif.agent.app.pack"})
PACK_PART_RULE = (
    "a pack imports the core from the Public and Extension modules of contracts, sdk, "
    "blocks and bridge (motif/agent/_surface.py), and Pack from app.pack"
)
PACK_TEST_RULE = (
    "pack tests import the core from contracts, sdk, blocks and bridge, "
    "or the app API in motif.agent and motif.agent.app.pack"
)
DYNAMIC_IMPORTS = frozenset({"__import__", "import_module", "resolve_name"})
SPEC_FINDERS = frozenset({"find_spec"})
LOADER_MODULES = frozenset({"importlib", "importlib.util", "pkgutil"})
RUN_TIME = " at run time"
RELATIVE_RULE = "import by the absolute path, so the boundary rules can check it"
RUN_TIME_RULE = (
    "name the module in a string or a module-level string constant, "
    "so the boundary rules can check it"
)
IO_GROUP = "integration"
IO_MODULES = frozenset(
    {
        "_io",
        "_posixsubprocess",
        "_socket",
        "_sqlite3",
        "_ssl",
        "_winapi",
        "aiohttp",
        "asyncio.subprocess",
        "concurrent.futures.process",
        "ctypes",
        "dbm",
        "fcntl",
        "filecmp",
        "fileinput",
        "ftplib",
        "glob",
        "http",
        "httpx",
        "imaplib",
        "linecache",
        "mailbox",
        "mmap",
        "msvcrt",
        "multiprocessing",
        "netrc",
        "nntplib",
        "nt",
        "os",
        "pathlib",
        "poplib",
        "posix",
        "pty",
        "requests",
        "shelve",
        "shutil",
        "smtplib",
        "socket",
        "socketserver",
        "sqlite3",
        "ssl",
        "subprocess",
        "tempfile",
        "urllib",
        "urllib3",
        "webbrowser",
        "winreg",
        "xmlrpc",
        "zipimport",
    }
)
IO_FUNCTIONS = frozenset(
    {
        "asyncio.create_subprocess_exec",
        "asyncio.create_subprocess_shell",
        "asyncio.open_connection",
        "asyncio.open_unix_connection",
        "asyncio.start_server",
        "asyncio.start_unix_server",
        "builtins.open",
        "codecs.open",
        "concurrent.futures.ProcessPoolExecutor",
        "io.FileIO",
        "io.open",
        "io.open_code",
    }
)
IO_NAMES = IO_MODULES | IO_FUNCTIONS
# Why: these read or write a file, unless they wrap an in-memory stream.
IO_OPENERS = frozenset(
    {
        "bz2.BZ2File",
        "bz2.open",
        "gzip.GzipFile",
        "gzip.open",
        "lzma.LZMAFile",
        "lzma.open",
        "tarfile.TarFile",
        "tarfile.TarFile.open",
        "tarfile.open",
        "wave.open",
        "zipfile.Path",
        "zipfile.PyZipFile",
        "zipfile.ZipFile",
    }
)
MEMORY_STREAMS = frozenset({"io.BytesIO", "io.StringIO"})
STREAM_KEYWORDS = frozenset({"file", "fileobj"})
LOOP_IO_METHODS = frozenset(
    {
        "connect_read_pipe",
        "connect_write_pipe",
        "create_connection",
        "create_datagram_endpoint",
        "create_server",
        "create_unix_connection",
        "create_unix_server",
        "sock_accept",
        "sock_connect",
        "subprocess_exec",
        "subprocess_shell",
    }
)
PURE_SUBMODULES = frozenset({"urllib.parse"})
PURE_TOOL_RULE = (
    "a pack outside the integration group computes from its arguments only: its tools "
    "declare key_scope='call' and it opens no file, socket or process"
)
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
ALLOWED_TESTS: dict[str, Allowed] = {}
ALLOWED_RUN_TIME: dict[str, Allowed] = {
    "agent/app/__init__.py": Allowed(
        "loads each production name from its motif.agent module in PRODUCTION_NAMES"
    ),
    "agent/blocks/catalog.py": Allowed(
        "loads each standard block from the module that blocks/standard.py names for it"
    ),
    "agent/blocks/document/provider.py": Allowed(
        "loads the optional third-party parser that its provider names"
    ),
}


@dataclass(frozen=True)
class Target:
    """A module that a call imports at run time; name is None when the checker cannot read it."""

    line: int
    name: str | None
    exact: bool


def relative(path: Path) -> str:
    base = SOURCE if path.is_relative_to(SOURCE) else ROOT
    return path.relative_to(base).as_posix()


def modules(tree: Path) -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(tree.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported(module: ast.Module) -> Iterator[tuple[int, str, str]]:
    """Each imported name with its line, and RUN_TIME when a call imports it."""
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, ""
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}", ""
    for target in run_time_targets(module):
        if target.name is not None:
            yield target.line, target.name, RUN_TIME


def constants(module: ast.Module) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in module.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            found[target.id] = value.value
    return found


def loader_names(module: ast.Module) -> dict[str, str]:
    """The bare names that call a loader, such as import_module or an alias of it."""
    found = {name: name for name in DYNAMIC_IMPORTS}
    for node in ast.walk(module):
        if isinstance(node, ast.ImportFrom) and node.module in LOADER_MODULES:
            for alias in node.names:
                if alias.name in DYNAMIC_IMPORTS | SPEC_FINDERS:
                    found[alias.asname or alias.name] = alias.name
    return found


def loader_of(function: ast.expr, names: dict[str, str]) -> str | None:
    if isinstance(function, ast.Name):
        return names.get(function.id)
    if not isinstance(function, ast.Attribute):
        return None
    if function.attr in DYNAMIC_IMPORTS:
        return function.attr
    owner = function.value
    if function.attr in SPEC_FINDERS and (
        (isinstance(owner, ast.Name) and owner.id == "util")
        or (isinstance(owner, ast.Attribute) and owner.attr == "util")
    ):
        return function.attr
    return None


def text_of(node: ast.expr | None, known: dict[str, str]) -> tuple[str, bool] | None:
    """The string an expression holds, and whether all of it is known or only its start."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, True
    if isinstance(node, ast.Name) and node.id in known:
        return known[node.id], True
    if isinstance(node, ast.JoinedStr):
        start = ""
        for value in node.values:
            part: ast.expr | None = value
            if isinstance(value, ast.FormattedValue):
                plain = value.conversion == -1 and value.format_spec is None
                part = value.value if plain else None
            text = text_of(part, known)
            if text is None or not text[1]:
                start += "" if text is None else text[0]
                return (start, False) if start else None
            start += text[0]
        return start, True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = text_of(node.left, known)
        if left is None or not left[1]:
            return left
        right = text_of(node.right, known)
        if right is None:
            return left[0], False
        return left[0] + right[0], right[1]
    return None


def argument(call: ast.Call, index: int, keyword: str) -> ast.expr | None:
    if len(call.args) > index:
        return call.args[index]
    return next((item.value for item in call.keywords if item.arg == keyword), None)


def run_time_targets(module: ast.Module) -> Iterator[Target]:
    known = constants(module)
    names = loader_names(module)
    for node in ast.walk(module):
        if not isinstance(node, ast.Call):
            continue
        loader = loader_of(node.func, names)
        if loader is None:
            continue
        line = node.lineno
        text = text_of(argument(node, 0, "name"), known)
        if text is None:
            yield Target(line, None, exact=False)
            continue
        name, exact = text
        if loader == "resolve_name" and ":" in name:
            name, exact = name.partition(":")[0], True
        if loader == "__import__":
            level = argument(node, 4, "level")
            if level is not None and not (isinstance(level, ast.Constant) and level.value == 0):
                yield Target(line, None, exact=False)
                continue
        if name.startswith("."):
            package = text_of(argument(node, 1, "package"), known)
            if not exact or package is None or not package[1] or loader == "__import__":
                yield Target(line, None, exact=False)
                continue
            name = importlib.util.resolve_name(name, package[0])
        if not exact:
            name = name[:-1] if name.endswith(".") else name.rpartition(".")[0]
        yield Target(line, name or None, exact)


def relative_problems(path: Path, module: ast.Module) -> Iterator[str]:
    for node in ast.walk(module):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            target = "." * node.level + (node.module or "")
            where = f"{relative(path)}:{node.lineno}"
            yield f"{where}: a relative import from {target}; {RELATIVE_RULE}"


def run_time_problems(path: Path, module: ast.Module) -> Iterator[str]:
    for target in run_time_targets(module):
        if not target.exact:
            yield (
                f"{relative(path)}:{target.line}: a run-time import whose module "
                f"the checker cannot read; {RUN_TIME_RULE}"
            )


def supported_module(module: str) -> bool:
    """Public or Extension per motif.agent._surface; without the core, any module passes."""
    surface = loaded("motif.agent._surface")
    return surface is None or bool(surface.supported(module))


def pack_part_allowed(module: str, name: str | None, *, tests: bool) -> bool:
    parts = module.split(".")
    if len(parts) > 2 and parts[2] in PACK_PARTS:
        if supported_module(module):
            return True
        return name is not None and supported_module(f"{module}.{name}")
    if tests and module in PACK_TEST_MODULES and name is not None:
        return True
    return (module, name) in PACK_NAMES


def pack_part_problems(path: Path, module: ast.Module, pack: str, *, tests: bool) -> Iterator[str]:
    where = relative(path)
    rule = PACK_TEST_RULE if tests else PACK_PART_RULE
    for node in ast.walk(module):
        found: list[tuple[str, str | None]]
        if isinstance(node, ast.Import):
            found = [(alias.name, None) for alias in node.names if in_core(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found = [(node.module, a.name) for a in node.names] if in_core(node.module) else []
        else:
            continue
        for source, name in found:
            if not pack_part_allowed(source, name, tests=tests):
                target = source if name is None else f"{source}.{name}"
                yield f"{where}:{node.lineno}: pack {pack} imports {target}; {rule}"
    for loading in run_time_targets(module):
        name = loading.name
        if name is not None and in_core(name) and not pack_part_allowed(name, None, tests=tests):
            yield f"{where}:{loading.line}: pack {pack} imports {name}{RUN_TIME}; {rule}"


def module_aliases(module: ast.Module) -> dict[str, str]:
    """Each local name an import binds, with the dotted name it stands for."""
    found: dict[str, str] = {}
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.partition(".")[0]
                found[local] = alias.name if alias.asname else local
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                found[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return found


def qualified(node: ast.expr, aliases: dict[str, str]) -> str | None:
    """The dotted name an expression of names and attributes reads, through the imports."""
    if isinstance(node, ast.Name):
        return aliases.get(node.id)
    if isinstance(node, ast.Attribute):
        owner = qualified(node.value, aliases)
        return None if owner is None else f"{owner}.{node.attr}"
    return None


def in_memory(call: ast.Call, aliases: dict[str, str]) -> bool:
    """Whether an opener wraps a BytesIO or StringIO built in the call, not a path."""
    streams = [item.value for item in call.keywords if item.arg in STREAM_KEYWORDS]
    streams += call.args[:1]
    return any(
        isinstance(stream, ast.Call) and qualified(stream.func, aliases) in MEMORY_STREAMS
        for stream in streams
    )


def io_call_problem(node: ast.Call, aliases: dict[str, str]) -> str | None:
    function = node.func
    name = qualified(function, aliases)
    if isinstance(function, ast.Name) and function.id == "open" and name is None:
        return "calls open()"
    if name in IO_OPENERS and not in_memory(node, aliases):
        return f"opens {name} on a path, not on an in-memory stream"
    if isinstance(function, ast.Attribute) and function.attr in LOOP_IO_METHODS:
        return f"calls {function.attr}()"
    return None


def io_problems(path: Path, module: ast.Module, pack: str) -> Iterator[str]:
    where = relative(path)
    for line, name, how in imported(module):
        parts = name.split(".")
        dotted = {".".join(parts[: end + 1]) for end in range(len(parts))}
        if dotted & IO_NAMES and not dotted & PURE_SUBMODULES:
            yield f"{where}:{line}: pack {pack} imports {name}{how}; {PURE_TOOL_RULE}"
    aliases = module_aliases(module)
    for node in ast.walk(module):
        if isinstance(node, ast.Attribute):
            used = qualified(node, aliases)
            if used in IO_NAMES:
                yield f"{where}:{node.lineno}: pack {pack} uses {used}; {PURE_TOOL_RULE}"
        elif isinstance(node, ast.Call):
            problem = io_call_problem(node, aliases)
            if problem is not None:
                yield f"{where}:{node.lineno}: pack {pack} {problem}; {PURE_TOOL_RULE}"


def tool_scope_problems(path: Path, module: ast.Module, pack: str) -> Iterator[str]:
    where = relative(path)
    for node in ast.walk(module):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        if node.func.attr != "tool" or "name" not in keywords:
            continue
        scope = keywords.get("key_scope")
        if not (isinstance(scope, ast.Constant) and scope.value == "call"):
            yield (
                f"{where}:{node.lineno}: pack {pack} registers a tool without "
                f"key_scope='call'; {PURE_TOOL_RULE}"
            )


def import_problems(
    path: Path, module: ast.Module, pack: str | None, *, allowed: frozenset[str] = frozenset()
) -> Iterator[str]:
    where = relative(path)
    for line, name, how in imported(module):
        parts = name.split(".")
        if pack is None and parts[:2] == ["motif", "packs"]:
            yield f"{where}:{line}: the standard blocks import the pack module {name}{how}"
        if pack is None:
            continue
        if parts[:2] == ["motif", "agent"] and any(part.startswith("_") for part in parts):
            yield f"{where}:{line}: pack {pack} imports the internal path {name}{how}"
        if parts[:2] == ["motif", "packs"] and len(parts) > 2 and parts[2] != pack:
            if parts[2] not in allowed:
                yield f"{where}:{line}: pack {pack} imports {name}{how}; {LAYER_RULE}"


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
    for line, name, how in imported(module):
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
        yield f"{relative(path)}:{line}: {part} imports {name}{how}; {CORE_LAYER_RULE}"


def test_problems(path: Path, module: ast.Module) -> Iterator[str]:
    where = relative(path)
    for line, name, how in imported(module):
        if name.split(".")[:2] == ["motif", "packs"]:
            yield (
                f"{where}:{line}: a core test imports the pack module {name}{how}; "
                "test packs in their own tests"
            )
    yield from relative_problems(path, module)


def pack_test_problems(
    path: Path, module: ast.Module, pack: str, *, allowed: frozenset[str] = frozenset()
) -> Iterator[str]:
    where = relative(path)
    for line, name, how in imported(module):
        parts = name.split(".")
        if parts[:2] == ["motif", "packs"] and len(parts) > 2 and parts[2] not in {pack, *allowed}:
            yield (
                f"{where}:{line}: the tests of pack {pack} import another pack, {name}{how}; "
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
    for line, name, _ in imported(module):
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
    for target in run_time_targets(module):
        if target.name is not None and in_core(target.name) and exports(target.name) is None:
            yield (
                f"{where}:{target.line}: pack {pack} imports {target.name}{RUN_TIME}, "
                "a module without __all__"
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
    run_time: set[str] = set()
    for path, module in modules(CORE):
        found += import_problems(path, module, None)
        found += layer_problems(path, module, upward)
        found += relative_problems(path, module)
        unread = list(run_time_problems(path, module))
        if relative(path) in ALLOWED_RUN_TIME:
            run_time.add(relative(path))
            if not unread:
                found.append(f"{relative(path)}: may import at run time but no longer does")
        else:
            found += unread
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
    found += [
        f"{where}: may import at run time but does not exist"
        for where in sorted(set(ALLOWED_RUN_TIME) - run_time)
    ]
    found += core_test_problems()
    if any((SOURCE / "packs").rglob("*.py")):
        found.append("packs: the core holds no pack; a pack lives in packs/<group>/<pack>/")
    projects = pack_projects(ROOT)
    for project in projects:
        allowed = lower_layers(project, projects) | (SHARED_PACK if project.shared else frozenset())
        found += declared_problems(project, projects)
        for path, module in modules(project.source):
            found += pack_module_problems(path, module)
            found += import_problems(path, module, project.name, allowed=allowed)
            found += public_problems(path, module, project.name)
            found += pack_part_problems(path, module, project.name, tests=False)
            if project.group == "locale":
                found += locale_problems(path, module)
            if project.group != IO_GROUP:
                found += io_problems(path, module, project.name)
                found += tool_scope_problems(path, module, project.name)
        for path, module in modules(project.tests):
            found += pack_module_problems(path, module)
            found += pack_test_problems(path, module, project.name, allowed=allowed)
            found += public_problems(path, module, project.name)
            found += pack_part_problems(path, module, project.name, tests=True)
    found += shared_problems(ROOT / SHARED_SOURCE)
    return found


def pack_module_problems(path: Path, module: ast.Module) -> Iterator[str]:
    """A pack, its tests and the shared code import by absolute, readable paths."""
    yield from relative_problems(path, module)
    yield from run_time_problems(path, module)


def shared_problems(shared: Path) -> list[str]:
    """The shared code keeps the pack rules and imports no pack."""
    found: list[str] = []
    for path, module in modules(shared) if shared.is_dir() else ():
        found += pack_module_problems(path, module)
        found += import_problems(path, module, "_shared")
        found += public_problems(path, module, "_shared")
        found += pack_part_problems(path, module, "_shared", tests=False)
        found += io_problems(path, module, "_shared")
    return found


def main() -> int:
    failures = problems()
    if not failures:
        print("ok  the standard blocks import no pack and hold no language or country data")
        print("ok  core tests import no pack; packs import only lower layers they depend on")
        print("ok  packs import the core only from its Public and Extension modules and app.pack")
        print("ok  each part of motif.agent imports only lower parts")
        print("ok  packs outside the integration group declare key_scope='call' and do no I/O")
        print("ok  imports are absolute, and each run-time import names its module")
        for where, allowed in {**ALLOWED, **ALLOWED_TESTS, **ALLOWED_RUN_TIME}.items():
            print(f"    allowed: {where}: {allowed.reason}")
        for (where, target), allowed in ALLOWED_UPWARD.items():
            print(f"    allowed: {where} -> {target}: {allowed.reason}")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
