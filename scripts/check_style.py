"""Check the code style rules that ruff does not cover."""

import ast
import io
import re
import sys
import tokenize
from collections.abc import Iterator
from pathlib import Path
from types import MappingProxyType

from motif.agent.sdk.naming import VERBS
from workspace import ROOT, motif_relative, motif_roots, pack_code, pack_projects, pack_sources

SOURCE = ROOT / "src" / "motif"
ONE_DIRECTIVE = (
    r"#\s*(?:"
    r"noqa(?::\s*[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*(?:\s+--\s+\S[^#]*)?)?"
    r"|type:\s*ignore(?:\[[a-z0-9_-]+(?:\s*,\s*[a-z0-9_-]+)*\])?"
    r"|pragma:\s*no\s+(?:cover|branch)"
    r"|fmt:\s*(?:off|on|skip)"
    r")"
)
DIRECTIVE = re.compile(rf"{ONE_DIRECTIVE}(?:\s+{ONE_DIRECTIVE})*\s*")
WHY_COMMENT = re.compile(r"# Why: \S.*")
CONTINUED = re.compile(r"# \S.*")
TOOL_DESCRIPTIONS = "_tools.py"
CLOCK_READS = frozenset({"now", "today", "utcnow"})
CLOCK_CLASSES = frozenset({"date", "datetime"})
TIME_READS = frozenset({"time", "time_ns"})
MUTABLE = (ast.Dict, ast.List, ast.Set, ast.DictComp, ast.ListComp, ast.SetComp)
MUTABLE_CALLS = frozenset({"dict", "list", "set"})
CONSTANT = re.compile(r"^[A-Z][A-Z0-9_]*$")
CLOCK_OWNERS = frozenset({"agent/core/runs/clock.py"})
JSON_OWNER = "agent/core/digest.py"
ID_OWNER = "agent/core/runs/ids.py"
RANDOM_IDS = frozenset({"uuid1", "uuid4", "uuid7"})
RAISED = frozenset({"ValueError", "TypeError", "SdkError"})
MAX_PACK_MODULE_LINES = 300
MAX_TOOLS_LINES = 150
MAX_PACK_DIRECTORY_KINDS = 8
EXPORTING_PARTS = frozenset({"core", "sdk", "ext", "bridge", "devtools"})
TOKEN_CALLS = frozenset({"token_bytes", "token_hex", "token_urlsafe"})
REASONS_OWNER = "agent/core/mediation/reasons.py"
REASON_MEMBER = re.compile(r'^\s+[A-Z][A-Z0-9_]* = "([a-z_]+)"$', re.MULTILINE)
ANY_DIGIT = "\\d"
STRING_TOKENS = frozenset({tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)})
LOCK_CLASSES = frozenset({"Lock", "RLock"})
LOCK_ATTRIBUTE = re.compile(r"^_(?:[a-z][a-z0-9_]*_)?lock$")
LOCK_GLOBAL = re.compile(r"^_?[A-Z][A-Z0-9_]*_LOCK$")
REPRODUCIBLE = MappingProxyType({"derandomize": True, "database": None, "deadline": None})
COMPUTED_PREFIX = re.compile(r"^\{([^{}]+)\}:")
COMPUTED_PATHS = frozenset(
    {"BLOCK", "MODULE", "module", "policy.module", "self.module", "source_file"}
)


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def python_files(*trees: Path) -> Iterator[Path]:
    for tree in trees:
        yield from sorted(tree.rglob("*.py"))


def comment_problems(path: Path) -> Iterator[str]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    reason_ends = 0
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        row, column = token.start
        alone = not lines[row - 1][:column].strip()
        if WHY_COMMENT.fullmatch(token.string):
            reason_ends = row if alone else 0
            continue
        if alone and reason_ends and row == reason_ends + 1 and CONTINUED.fullmatch(token.string):
            reason_ends = row
            continue
        if not DIRECTIVE.fullmatch(token.string):
            yield (
                f"{relative(path)}:{row}: a comment; name and structure explain code, and "
                "only a non-obvious reason is written, as '# Why: ...'"
            )


def noqa_problems(path: Path) -> Iterator[str]:
    source = path.read_text(encoding="utf-8")
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and "noqa" in token.string and " -- " not in token.string:
            yield f"{relative(path)}:{token.start[0]}: a noqa needs a reason after ' -- '"


def docstring_problems(path: Path) -> Iterator[str]:
    if path.name == TOOL_DESCRIPTIONS:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            text = ast.get_docstring(node)
            if text is not None and len(text.splitlines()) > 1:
                line = node.body[0].lineno
                yield f"{relative(path)}:{line}: a docstring longer than one line"


def message_of(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(str(value.value))
            elif isinstance(value, ast.FormattedValue):
                parts.append("{" + ast.unparse(value.value) + "}")
        return "".join(parts)
    return None


def module_paths() -> frozenset[str]:
    found = {
        path.relative_to(motif).as_posix()
        for motif in motif_roots(ROOT, SOURCE)
        for path in motif.rglob("*.py")
    }
    return frozenset(found | {path.removeprefix("agent/") for path in found})


def assignments(tree: ast.Module) -> Iterator[tuple[ast.stmt, list[ast.expr], ast.expr]]:
    """Each top-level assignment with a value: the statement, its targets and the value."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            yield node, node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            yield node, [node.target], node.value


def path_constants(tree: ast.Module, known: frozenset[str]) -> frozenset[str]:
    found: set[str] = set()
    for _, targets, value in assignments(tree):
        if isinstance(value, ast.Constant) and value.value in known:
            found.update(target.id for target in targets if isinstance(target, ast.Name))
    return frozenset(found)


def computed_path(message: str, constants: frozenset[str]) -> bool:
    match = COMPUTED_PREFIX.match(message)
    return match is not None and (match.group(1) in COMPUTED_PATHS or match.group(1) in constants)


def message_problems(path: Path, known: frozenset[str]) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    constants = path_constants(tree, known)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
            continue
        name = getattr(node.exc.func, "id", getattr(node.exc.func, "attr", None))
        if name not in RAISED or not node.exc.args:
            continue
        message = message_of(node.exc.args[0])
        if message is None or computed_path(message, constants):
            continue
        if message.split(": ", 1)[0] not in known:
            yield f"{relative(path)}:{node.lineno}: an error message starts with '<module path>: '"


def own_path_problems(path: Path) -> Iterator[str]:
    own = motif_relative(path.resolve(), ROOT)
    if own is None:
        return
    prefix = f"{own.removeprefix('agent/')}: "
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines = sorted(
        {
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.startswith(prefix)
        }
    )
    for line in lines:
        yield f"{relative(path)}:{line}: write the module path as {{MODULE}}, not as text"


def constant_values(tree: ast.Module) -> set[int]:
    found: set[int] = set()
    for _, targets, value in assignments(tree):
        if any(isinstance(t, ast.Name) and CONSTANT.fullmatch(t.id) for t in targets):
            found.update(id(child) for child in ast.walk(value))
    return found


def path_literal_problems(path: Path, known: frozenset[str]) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    allowed = constant_values(tree)
    lines = sorted(
        {
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in allowed
            and node.value.split(": ", 1)[0] in known
        }
    )
    for line in lines:
        yield (
            f"{relative(path)}:{line}: a module path written as text; use the MODULE "
            "constant of that module"
        )


def exports_problems(path: Path) -> Iterator[str]:
    own = motif_relative(path.resolve(), ROOT)
    if own is None or path.name.startswith("_"):
        return
    parts = own.split("/")
    if len(parts) < 3 or parts[0] != "agent" or parts[1] not in EXPORTING_PARTS:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if any(isinstance(target, ast.Name) and target.id == "__all__" for target in targets):
            return
    yield f"{relative(path)}: a public module lists its exports in __all__"


def token_problems(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node.func, "attr", getattr(node.func, "id", None)) not in TOKEN_CALLS:
            continue
        sizes = [*node.args, *(keyword.value for keyword in node.keywords)]
        if not sizes or isinstance(sizes[0], ast.Constant):
            yield (
                f"{relative(path)}:{node.lineno}: give a secret's size as a <NAME>_BYTES constant"
            )


def refusal_reasons(root: Path) -> frozenset[str]:
    owner = root / "src" / "motif" / REASONS_OWNER
    if not owner.exists():
        return frozenset()
    return frozenset(REASON_MEMBER.findall(owner.read_text(encoding="utf-8")))


def reason_problems(path: Path, reasons: frozenset[str]) -> Iterator[str]:
    if motif_relative(path, ROOT, SOURCE) == REASONS_OWNER:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines = sorted(
        {
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and node.value in reasons
        }
    )
    for line in lines:
        yield (
            f"{relative(path)}:{line}: a built-in refusal reason written as text; use RefusalReason"
        )


def pack_problems(path: Path) -> Iterator[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "float":
            yield f"{relative(path)}:{node.lineno}: float() in a pack; amounts are Decimal"
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in STRING_TOKENS and ANY_DIGIT in token.string:
            yield (
                f"{relative(path)}:{token.start[0]}: \\d in a pack matches the digits of every "
                "script; write [0-9] and fold full-width digits with _shared.digits"
            )


def reads_json(node: ast.AST) -> bool:
    if isinstance(node, ast.Name | ast.Attribute):
        return (node.id if isinstance(node, ast.Name) else node.attr) == "JSONDecoder"
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    target = node.func
    if getattr(target.value, "id", None) == "json" and target.attr in {"load", "loads"}:
        return True
    return target.attr == "json" and not node.args and not node.keywords


def json_problems(path: Path) -> Iterator[str]:
    if motif_relative(path, ROOT, SOURCE) == JSON_OWNER:
        return
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if reads_json(node):
            line = getattr(node, "lineno", 0)
            yield (
                f"{relative(path)}:{line}: read JSON with strict_json or exact_json "
                "from motif.agent.core.digest"
            )


def mutable_problems(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node, targets, value in assignments(tree):
        names = [t.id for t in targets if isinstance(t, ast.Name) and CONSTANT.fullmatch(t.id)]
        called = isinstance(value, ast.Call) and getattr(value.func, "id", None) in MUTABLE_CALLS
        if names and (isinstance(value, MUTABLE) or called):
            yield (
                f"{relative(path)}:{node.lineno}: {names[0]} is a mutable constant; "
                "use MappingProxyType, tuple or frozenset"
            )


def clock_names(tree: ast.Module) -> tuple[set[str], set[str], set[str], set[str]]:
    modules, classes, times, functions = {"datetime"}, set(CLOCK_CLASSES), {"time"}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "datetime":
                    modules.add(alias.asname or alias.name)
                elif alias.name == "time":
                    times.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module in {"datetime", "time"}:
            for alias in node.names:
                if node.module == "datetime" and alias.name in CLOCK_CLASSES:
                    classes.add(alias.asname or alias.name)
                elif node.module == "time" and alias.name in TIME_READS:
                    functions.add(alias.asname or alias.name)
    return modules, classes, times, functions


def reads_clock(call: ast.Call, names: tuple[set[str], set[str], set[str], set[str]]) -> bool:
    modules, classes, times, functions = names
    function = call.func
    if isinstance(function, ast.Name):
        return function.id in functions
    if not isinstance(function, ast.Attribute):
        return False
    owner = function.value
    if function.attr in CLOCK_READS:
        if isinstance(owner, ast.Name):
            return owner.id in classes
        return (
            isinstance(owner, ast.Attribute)
            and owner.attr in CLOCK_CLASSES
            and isinstance(owner.value, ast.Name)
            and owner.value.id in modules
        )
    return function.attr in TIME_READS and isinstance(owner, ast.Name) and owner.id in times


def id_problems(path: Path) -> Iterator[str]:
    if motif_relative(path, ROOT, SOURCE) == ID_OWNER:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", None))
        if name in RANDOM_IDS:
            yield (
                f"{relative(path)}:{node.lineno}: make identifiers with core.runs.ids.new_id "
                "and secrets with the secrets module"
            )


def clock_problems(path: Path) -> Iterator[str]:
    if motif_relative(path, ROOT, SOURCE) in CLOCK_OWNERS:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = clock_names(tree)
    lines = sorted(
        {
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and reads_clock(node, names)
        }
    )
    for number in lines:
        yield f"{relative(path)}:{number}: read the time from an injected clock or argument"


def builds_lock(node: ast.expr) -> bool:
    if not isinstance(node, ast.Call):
        return False
    function = node.func
    name = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
    return name in LOCK_CLASSES


def every_assignment(tree: ast.Module) -> Iterator[tuple[ast.stmt, list[ast.expr], ast.expr]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            yield node, node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            yield node, [node.target], node.value


def lock_problems(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for statement, targets, value in every_assignment(tree):
        if not builds_lock(value):
            continue
        for target in targets:
            if isinstance(target, ast.Attribute) and not LOCK_ATTRIBUTE.match(target.attr):
                yield (
                    f"{relative(path)}:{statement.lineno}: a lock attribute is named "
                    f"_lock or _<subject>_lock, not {target.attr}"
                )
            elif isinstance(target, ast.Name) and not LOCK_GLOBAL.match(target.id):
                yield (
                    f"{relative(path)}:{statement.lineno}: a module lock is named "
                    f"_<SUBJECT>_LOCK, not {target.id}"
                )


def imports_settings(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == "hypothesis"
        and any(alias.name == "settings" for alias in node.names)
        for node in ast.walk(tree)
    )


def hypothesis_problems(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    if not imports_settings(tree):
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or getattr(node.func, "id", None) != "settings":
            continue
        given = {
            keyword.arg: keyword.value.value
            for keyword in node.keywords
            if keyword.arg in REPRODUCIBLE and isinstance(keyword.value, ast.Constant)
        }
        if any(given.get(name, ...) is not wanted for name, wanted in REPRODUCIBLE.items()):
            yield (
                f"{relative(path)}:{node.lineno}: hypothesis settings(...) give "
                "derandomize=True, database=None, deadline=None so every run is the same"
            )


def tool_problems(path: Path) -> Iterator[str]:
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if node.name.startswith("_"):
            continue
        verb, _, topic = node.name.partition("_")
        if not isinstance(node, ast.AsyncFunctionDef) or verb not in VERBS or not topic:
            yield (
                f"{relative(path)}:{node.lineno}: a tool in _tools.py is "
                f"async def <verb>_<topic> with a verb from sdk.naming.VERBS, not {node.name}"
            )


def test_name_problems(path: Path) -> Iterator[str]:
    folder = path.parent.name
    project = path.parent.parent
    if folder == "tests" and project.parent.parent == ROOT / "packs":
        if path.name.startswith("test_") and not path.name.startswith(f"test_{project.name}_"):
            yield (
                f"{relative(path)}: tests of the pack {project.name} are named "
                f"test_{project.name}_<topic>.py"
            )
        return
    if path.name.startswith("test_") and folder != "tests":
        if not path.name.startswith(f"test_{folder}_"):
            yield f"{relative(path)}: tests in tests/{folder} are named test_{folder}_<topic>.py"


def line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def size_warnings(path: Path) -> Iterator[str]:
    lines = line_count(path)
    if path.name == TOOL_DESCRIPTIONS and lines > MAX_TOOLS_LINES:
        yield (
            f"{relative(path)}: {lines} lines of tool wrappers (over {MAX_TOOLS_LINES}); "
            "keep each tool a thin call into its topic module"
        )
    elif lines > MAX_PACK_MODULE_LINES:
        yield (
            f"{relative(path)}: {lines} lines (over {MAX_PACK_MODULE_LINES}); "
            "consider splitting the topic"
        )


def entry_kind(entry: Path) -> str:
    return entry.stem.lstrip("_").split("_")[0]


def directory_warnings(directory: Path) -> Iterator[str]:
    for folder in sorted([directory, *(p for p in directory.rglob("*") if p.is_dir())]):
        if folder.name == "__pycache__":
            continue
        entries = [
            entry
            for entry in folder.iterdir()
            if entry.name not in {"__init__.py", "__pycache__", "py.typed"}
            and (entry.is_dir() or entry.suffix == ".py")
        ]
        kinds = sorted({entry_kind(entry) for entry in entries})
        if len(kinds) > MAX_PACK_DIRECTORY_KINDS:
            yield (
                f"{relative(folder)}: {len(kinds)} different modules and folders (over "
                f"{MAX_PACK_DIRECTORY_KINDS}); consider grouping them into areas"
            )


def warnings() -> list[str]:
    found: list[str] = []
    for _, directory in pack_sources(ROOT):
        for path in python_files(directory):
            found += size_warnings(path)
        found += directory_warnings(directory)
    return found


def problems() -> list[str]:
    found: list[str] = []
    projects = pack_projects(ROOT)
    for path in python_files(ROOT / "src", ROOT / "scripts", ROOT / "tests", ROOT / "packs"):
        found += comment_problems(path)
    known = module_paths()
    reasons = refusal_reasons(ROOT)
    sources = (ROOT / "src", *(project.directory / "src" for project in projects))
    for path in python_files(*sources, *pack_code(ROOT)[len(projects) :]):
        found += docstring_problems(path)
        found += noqa_problems(path)
        found += clock_problems(path)
        found += id_problems(path)
        found += json_problems(path)
        found += mutable_problems(path)
        found += message_problems(path, known)
        found += own_path_problems(path)
        found += path_literal_problems(path, known)
        found += exports_problems(path)
        found += token_problems(path)
        found += reason_problems(path, reasons)
        found += lock_problems(path)
    for path in python_files(*pack_code(ROOT)):
        found += pack_problems(path)
        if path.name == TOOL_DESCRIPTIONS:
            found += tool_problems(path)
    for path in python_files(ROOT / "tests", *(project.tests for project in projects)):
        found += test_name_problems(path)
        found += hypothesis_problems(path)
    return found


def main() -> int:
    for warning in warnings():
        print(f"warn {warning}")
    failures = problems()
    if not failures:
        print("ok  comments, docstrings, errors, clocks, floats, constants, locks, tools, tests")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
