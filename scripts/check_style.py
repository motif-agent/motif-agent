"""Check the code style rules that ruff does not cover (see CONTRIBUTING.ko.md)."""

import argparse
import ast
import io
import re
import sys
import tokenize
from collections.abc import Iterator
from pathlib import Path

from workspace import (
    ROOT,
    Rule,
    pack_code,
    pack_projects,
    rule_table,
    tystio_relative,
    tystio_roots,
)

SOURCE = ROOT / "src" / "tystio"
TOOL_DESCRIPTIONS = "_tools.py"
CLOCK_READS = frozenset({"now", "today", "utcnow"})
CLOCK_CLASSES = frozenset({"date", "datetime"})
TIME_READS = frozenset({"time", "time_ns"})
MUTABLE = (ast.Dict, ast.List, ast.Set, ast.DictComp, ast.ListComp, ast.SetComp)
MUTABLE_CALLS = frozenset({"dict", "list", "set"})
CONSTANT = re.compile(r"^[A-Z][A-Z0-9_]*$")
CLOCK_OWNERS = frozenset({"agent/platform/clock.py"})
JSON_OWNER = "agent/kernel/digest.py"
ID_OWNER = "agent/platform/ids.py"
RANDOM_IDS = frozenset({"uuid1", "uuid4", "uuid7"})
RAISED = frozenset({"ValueError", "TypeError", "SdkError"})
EXPORTING_PARTS = frozenset(
    {"kernel", "ports", "platform", "adapters", "_internal", "sdk", "ext", "bridge", "devtools"}
)
TOKEN_CALLS = frozenset({"token_bytes", "token_hex", "token_urlsafe"})
REASONS_OWNER = "agent/kernel/reasons.py"
REASON_MEMBER = re.compile(r'^\s+[A-Z][A-Z0-9_]* = "([a-z_]+)"$', re.MULTILINE)
ANY_DIGIT = "\\d"
STRING_TOKENS = frozenset({tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)})
COMPUTED_PREFIX = re.compile(r"^\{([^{}]+)\}:")
COMPUTED_PATHS = frozenset(
    {"BLOCK", "MODULE", "module", "policy.module", "self.module", "source_file"}
)


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def python_files(*trees: Path) -> Iterator[Path]:
    for tree in trees:
        yield from sorted(tree.rglob("*.py"))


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
        path.relative_to(tystio).as_posix()
        for tystio in tystio_roots(ROOT, SOURCE)
        for path in tystio.rglob("*.py")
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
    own = tystio_relative(path.resolve(), ROOT)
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
    expected = own.removeprefix("agent/")
    for node, targets, value in assignments(tree):
        named = any(isinstance(t, ast.Name) and t.id == "MODULE" for t in targets)
        if named and isinstance(value, ast.Constant) and value.value != expected:
            yield f"{relative(path)}:{node.lineno}: MODULE is {value.value!r}, not {expected!r}"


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
    own = tystio_relative(path.resolve(), ROOT)
    if own is None or path.name.startswith("_"):
        return
    parts = own.split("/")
    if len(parts) < 3 or parts[0] != "agent" or parts[1] not in EXPORTING_PARTS:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for _, targets, _ in assignments(tree):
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
    owner = root / "src" / "tystio" / REASONS_OWNER
    if not owner.exists():
        return frozenset()
    return frozenset(REASON_MEMBER.findall(owner.read_text(encoding="utf-8")))


def reason_problems(path: Path, reasons: frozenset[str]) -> Iterator[str]:
    if tystio_relative(path, ROOT, SOURCE) == REASONS_OWNER:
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
    if tystio_relative(path, ROOT, SOURCE) == JSON_OWNER:
        return
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if reads_json(node):
            line = getattr(node, "lineno", 0)
            yield (
                f"{relative(path)}:{line}: read JSON with strict_json or exact_json "
                "from tystio.agent.kernel.digest"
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
    if tystio_relative(path, ROOT, SOURCE) == ID_OWNER:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", None))
        if name in RANDOM_IDS:
            yield (
                f"{relative(path)}:{node.lineno}: make identifiers with "
                "platform.ids.new_id and secrets with the secrets module"
            )


def clock_problems(path: Path) -> Iterator[str]:
    if tystio_relative(path, ROOT, SOURCE) in CLOCK_OWNERS:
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


def problems() -> list[str]:
    found: list[str] = []
    projects = pack_projects(ROOT)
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
    for path in python_files(*pack_code(ROOT)):
        found += pack_problems(path)
    for path in python_files(ROOT / "tests", *(project.tests for project in projects)):
        found += test_name_problems(path)
    return found


RULES = (
    Rule(
        "STY101",
        "코어 `src`, 팩 소스",
        "docstring이 여러 줄임(`_tools.py` 제외)",
    ),
    Rule(
        "STY102",
        "코어 `src`, 팩 소스",
        "`noqa`에 ` -- 사유`가 없음",
    ),
    Rule(
        "STY103",
        "코어 `src`, 팩 소스",
        "`raise ValueError`·`TypeError`·`SdkError`의 첫 인자가 문자열 리터럴이나 "
        "f-string인데 실제 모듈 경로(`sdk/naming.py`, `packs/ko/text.py` 등) + `: `로 "
        "시작하지 않음. `{MODULE}:`, `{BLOCK}:`, `{module}:`, `{self.module}:`, "
        "`{policy.module}:`, `{source_file}:`, 경로 문자열 상수도 인정",
    ),
    Rule(
        "STY104",
        "코어 `src`, 팩 소스",
        "모듈이 자기 경로(`sdk/x.py: `)로 시작하는 문자열을 직접 쓰거나(`{MODULE}`로 씀), "
        "`MODULE` 상수의 값이 자기 경로가 아님",
    ),
    Rule(
        "STY105",
        "코어 `src`, 팩 소스",
        "모듈 경로(`kernel/x.py`, `kernel/x.py: ...`)를 문자열로 씀. 대문자 상수(`MODULE = "
        '"..."`)의 값만 예외이고, 다른 모듈의 경로는 그 모듈의 `MODULE`을 import해 씀',
    ),
    Rule(
        "STY106",
        "코어 `src`",
        "`kernel`·`ports`·`platform`·`adapters`·`_internal`·`sdk`·`ext`·`bridge`·`devtools`의 "
        "모듈"
        "(이름이 `_`로 시작하지 않고 "
        "`__init__.py`가 아님)에 모듈 수준 `__all__`이 없음",
    ),
    Rule(
        "STY107",
        "코어 `src`, 팩 소스",
        "`secrets.token_hex`·`token_urlsafe`·`token_bytes`에 크기를 숫자 리터럴로 주거나 "
        "생략함. `<이름>_BYTES` 상수로 줌",
    ),
    Rule(
        "STY108",
        "코어 `src`, 팩 소스",
        "`RefusalReason`의 값과 같은 문자열을 그대로 씀(`kernel/reasons.py`만 예외). "
        "`RefusalReason.<이름>`으로 씀",
    ),
    Rule(
        "STY109",
        "코어 `src`, 팩 소스",
        "`uuid1`·`uuid4`·`uuid7`을 부름(`platform/ids.py`만 예외)",
    ),
    Rule(
        "STY110",
        "코어 `src`, 팩 소스",
        "현재 시각을 읽음: `date`/`datetime`의 `now`·`today`·`utcnow`, "
        "`time.time`·`time_ns`. 읽을 수 있는 모듈은 `platform/clock.py` 하나이고 "
        "`time.monotonic`은 허용",
    ),
    Rule(
        "STY111",
        "팩 소스",
        "`float()`를 부름",
    ),
    Rule(
        "STY112",
        "팩 소스",
        "문자열 안에 `\\d`를 씀. `[0-9]`를 씀",
    ),
    Rule(
        "STY113",
        "코어 `src`, 팩 소스",
        "`json.loads`·`json.load`·`JSONDecoder`·`.json()`을 씀(`kernel/digest.py`만 예외)",
    ),
    Rule(
        "STY114",
        "코어 `src`, 팩 소스",
        "대문자 모듈 상수가 dict·list·set(리터럴, 컴프리헨션, `dict()` 등)임. "
        "`MappingProxyType`, tuple, frozenset을 씀",
    ),
    Rule(
        "STY115",
        "`tests`, 팩 tests(`tests/` 바로 아래 파일 제외)",
        "테스트 파일 이름이 팩은 `test_<팩>_*.py`, 그 밖의 폴더는 `test_<바로 위 "
        "폴더>_*.py`가 아님",
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the rule table of CONTRIBUTING.ko.md section 14 and exit",
    )
    options = parser.parse_args(argv)
    if options.table:
        print(rule_table(RULES))
        return 0
    failures = problems()
    if not failures:
        print("ok  noqa reasons, docstrings, error prefixes, clocks, floats, constants, tests")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
