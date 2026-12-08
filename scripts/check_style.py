"""Check the code style rules that ruff does not cover (see CONTRIBUTING)."""

import ast
import io
import re
import sys
import tokenize
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "motif"
PACKS = SOURCE / "packs"
TREES = (ROOT / "src", ROOT / "scripts", ROOT / "tests")
DIRECTIVE = re.compile(r"#\s*(type:|noqa|pragma|fmt:|mypy:)")
TOOL_DESCRIPTIONS = "_tools.py"
CLOCK = re.compile(r"\b(?:datetime\.now|datetime\.utcnow|date\.today|time\.time)\(")
CLOCK_OWNERS = frozenset(
    {
        "agent/core/policy/bundle.py",
        "agent/devtools/manifest.py",
        "agent/sdk/execution/runtime.py",
    }
)
RAISED = frozenset({"ValueError", "TypeError", "SdkError"})


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def python_files(*trees: Path) -> Iterator[Path]:
    for tree in trees:
        yield from sorted(tree.rglob("*.py"))


def comment_problems(path: Path) -> Iterator[str]:
    source = path.read_text(encoding="utf-8")
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and not DIRECTIVE.match(token.string):
            yield f"{relative(path)}:{token.start[0]}: a comment; name and structure explain code"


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
    found = {path.relative_to(SOURCE).as_posix() for path in SOURCE.rglob("*.py")}
    return frozenset(found | {path.removeprefix("agent/") for path in found})


COMPUTED_PREFIX = re.compile(r"^\{[^}]+\}:")


def message_problems(path: Path, known: frozenset[str]) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
            continue
        name = getattr(node.exc.func, "id", getattr(node.exc.func, "attr", None))
        if name not in RAISED or not node.exc.args:
            continue
        message = message_of(node.exc.args[0])
        if message is None or COMPUTED_PREFIX.match(message):
            continue
        if message.split(": ", 1)[0] not in known:
            yield f"{relative(path)}:{node.lineno}: an error message starts with '<module path>: '"


def pack_problems(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "float":
            yield f"{relative(path)}:{node.lineno}: float() in a pack; amounts are Decimal"


def clock_problems(path: Path) -> Iterator[str]:
    if path.relative_to(SOURCE).as_posix() in CLOCK_OWNERS:
        return
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if CLOCK.search(line):
            yield f"{relative(path)}:{number}: read the time from an injected clock or argument"


def test_name_problems(path: Path) -> Iterator[str]:
    folder = path.parent.name
    if path.name.startswith("test_") and folder != "tests":
        if not path.name.startswith(f"test_{folder}_"):
            yield f"{relative(path)}: tests in tests/{folder} are named test_{folder}_<topic>.py"


def problems() -> list[str]:
    found: list[str] = []
    for path in python_files(*TREES):
        found += comment_problems(path)
    known = module_paths()
    for path in python_files(ROOT / "src"):
        found += docstring_problems(path)
        found += clock_problems(path)
        found += message_problems(path, known)
    for path in python_files(PACKS):
        found += pack_problems(path)
    for path in python_files(ROOT / "tests"):
        found += test_name_problems(path)
    return found


def main() -> int:
    failures = problems()
    if not failures:
        print("ok  no comments, one-line docstrings, error prefixes, clocks, floats, test names")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
