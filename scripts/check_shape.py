"""Check the shape of pack functions: arguments, results, literals, state and branches."""

import ast
import io
import re
import sys
import tokenize
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from workspace import ROOT, pack_code

CORE = ROOT / "src" / "motif" / "agent"
BASELINE = ROOT / "scripts" / "shape_baseline.txt"
BASELINE_CODES = frozenset({"MOT101", "MOT102"})
CORE_CODES = BASELINE_CODES | {"MOT104", "MOT105", "MOT106", "MOT108"}
PLAIN_NUMBERS = frozenset({0, 1, 2, 10, 100})
MAX_TUPLE_ITEMS = 2
MAX_STRING_STATES = 2
MAX_LOOP_NAMES = 10
MAX_CHAIN = 4
NOQA = re.compile(r"#\s*noqa(?::\s*(?P<codes>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*))?(?P<rest>.*)")
REASON = re.compile(r"\s+--\s+\S")
NUMBER_WORDS = frozenset(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy "
    "eighty ninety hundred thousand million billion".split()
)
type Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class Finding:
    line: int
    code: str
    message: str


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def positional_defaults(function: Function) -> Iterator[Finding]:
    if function.args.defaults:
        yield Finding(
            function.lineno,
            "MOT101",
            f"{function.name}: an argument with a default is positional; put it after *",
        )


def tuple_items(annotation: ast.expr | None) -> Iterator[ast.Subscript]:
    if isinstance(annotation, ast.BinOp):
        yield from tuple_items(annotation.left)
        yield from tuple_items(annotation.right)
    elif isinstance(annotation, ast.Subscript) and getattr(annotation.value, "id", "") == "tuple":
        yield annotation


def fixed_tuples(function: Function) -> Iterator[Finding]:
    for found in tuple_items(function.returns):
        items = found.slice.elts if isinstance(found.slice, ast.Tuple) else [found.slice]
        variable = any(isinstance(i, ast.Constant) and i.value is Ellipsis for i in items)
        if not variable and len(items) > MAX_TUPLE_ITEMS:
            yield Finding(
                function.lineno,
                "MOT102",
                f"{function.name}: returns a tuple of {len(items)}; return a frozen dataclass",
            )


def body_nodes(function: Function) -> Iterator[ast.AST]:
    for statement in function.body:
        yield from ast.walk(statement)


def literals(function: Function) -> Iterator[Finding]:
    for node in body_nodes(function):
        if not isinstance(node, ast.Constant):
            continue
        number = node.value
        if isinstance(number, bool) or not isinstance(number, int | float):
            continue
        if number not in PLAIN_NUMBERS:
            yield Finding(
                node.lineno,
                "MOT103",
                f"{function.name}: the number {number!r}; name it as a module constant",
            )


def compared_strings(node: ast.Compare) -> Iterator[str]:
    for compared in node.comparators:
        items = (
            compared.elts if isinstance(compared, ast.Tuple | ast.Set | ast.List) else [compared]
        )
        for item in items:
            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                yield item.value


def string_states(function: Function) -> Iterator[Finding]:
    seen: dict[str, set[str]] = {}
    for node in body_nodes(function):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name):
            seen.setdefault(node.left.id, set()).update(compared_strings(node))
    for name, values in sorted(seen.items()):
        if len(values) > MAX_STRING_STATES:
            yield Finding(
                function.lineno,
                "MOT104",
                f"{function.name}: {name} is compared with {len(values)} strings; use an enum",
            )


def assigned(statement: ast.AST) -> Iterator[str]:
    targets: list[ast.expr] = []
    if isinstance(statement, ast.Assign):
        targets = statement.targets
    elif isinstance(statement, ast.AugAssign | ast.AnnAssign):
        targets = [statement.target]
    for target in targets:
        yield from (node.id for node in ast.walk(target) if isinstance(node, ast.Name))


def loop_names(function: Function) -> Iterator[Finding]:
    loops = [node for node in body_nodes(function) if isinstance(node, ast.For | ast.While)]
    names = {name for loop in loops for node in ast.walk(loop) for name in assigned(node)}
    if len(names) > MAX_LOOP_NAMES:
        yield Finding(
            function.lineno,
            "MOT105",
            f"{function.name}: {len(names)} names change inside loops; "
            "keep the state in one object",
        )


def elif_length(node: ast.If) -> int:
    length = 1
    while len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
        length, node = length + 1, node.orelse[0]
    return length


def subject_of(test: ast.expr) -> ast.expr | None:
    if isinstance(test, ast.Subscript):
        return test.value
    if (
        isinstance(test, ast.Call)
        and isinstance(test.func, ast.Attribute)
        and test.func.attr == "get"
    ):
        return test.func.value
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        if isinstance(test.ops[0], ast.In | ast.NotIn) and isinstance(test.left, ast.Constant):
            return test.comparators[0]
        return subject_of(test.left)
    return None


def tested(node: ast.stmt) -> str | None:
    if not isinstance(node, ast.If) or node.orelse:
        return None
    subject = subject_of(node.test)
    return None if subject is None else ast.dump(subject)


def runs(statements: list[ast.stmt]) -> Iterator[int]:
    run, subject = 0, None
    for statement in statements:
        current = tested(statement)
        run = run + 1 if current is not None and current == subject else int(current is not None)
        subject = current
        yield run


def chains(function: Function) -> Iterator[Finding]:
    longest = max(
        (elif_length(node) for node in body_nodes(function) if isinstance(node, ast.If)),
        default=0,
    )
    blocks = [
        block
        for node in body_nodes(function)
        for block in (getattr(node, "body", None), getattr(node, "orelse", None))
        if isinstance(block, list)
    ]
    longest = max([longest, *(run for block in [function.body, *blocks] for run in runs(block))])
    if longest > MAX_CHAIN:
        yield Finding(
            function.lineno,
            "MOT106",
            f"{function.name}: {longest} branches in a row; map the cases to functions",
        )


def number_names(tree: ast.Module) -> Iterator[Finding]:
    for node in tree.body:
        value = getattr(node, "value", None)
        numeric = isinstance(value, ast.Constant | ast.BinOp | ast.UnaryOp) and not (
            isinstance(value, ast.Constant) and not isinstance(value.value, int | float)
        )
        for name in assigned(node) if numeric else ():
            words = set(name.lower().split("_"))
            if name.isupper() and words <= NUMBER_WORDS:
                yield Finding(
                    node.lineno, "MOT108", f"{name} names a number; name what the number means"
                )


CHECKS = (positional_defaults, fixed_tuples, literals, string_states, loop_names, chains)


def findings(tree: ast.Module) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for check in CHECKS:
                yield from check(node)
    yield from number_names(tree)


def directives(source: str) -> dict[int, tuple[frozenset[str], str]]:
    found: dict[int, tuple[frozenset[str], str]] = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        match = NOQA.match(token.string) if token.type == tokenize.COMMENT else None
        if match is not None:
            codes = frozenset(re.split(r"\s*,\s*", match.group("codes") or ""))
            found[token.start[0]] = (codes, match.group("rest"))
    return found


def problems_in(path: Path) -> Iterator[str]:
    source = path.read_text(encoding="utf-8")
    noqa = directives(source)
    for line, (_, rest) in sorted(noqa.items()):
        if not REASON.match(rest):
            yield f"{relative(path)}:{line}: MOT107 a noqa without a reason; add ' -- <reason>'"
    for finding in findings(ast.parse(source)):
        if finding.code not in noqa.get(finding.line, (frozenset(), ""))[0]:
            yield f"{relative(path)}:{finding.line}: {finding.code} {finding.message}"


def problems() -> list[str]:
    found: list[str] = []
    for directory in pack_code(ROOT):
        for path in sorted(directory.rglob("*.py")):
            found += problems_in(path)
    return found + (core_problems(read_baseline()) if CORE.is_dir() else [])


def core_findings(path: Path) -> Iterator[Finding]:
    source = path.read_text(encoding="utf-8")
    noqa = directives(source)
    for finding in findings(ast.parse(source)):
        allowed = noqa.get(finding.line, (frozenset(), ""))[0]
        if finding.code in CORE_CODES and finding.code not in allowed:
            yield finding


def core_counts() -> dict[tuple[str, str], list[Finding]]:
    counted: dict[tuple[str, str], list[Finding]] = {}
    for path in sorted(CORE.rglob("*.py")):
        for finding in core_findings(path):
            counted.setdefault((relative(path), finding.code), []).append(finding)
    return counted


def read_baseline() -> dict[tuple[str, str], int]:
    if not BASELINE.exists():
        return {}
    allowed: dict[tuple[str, str], int] = {}
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            path, code, count = line.split()
            allowed[(path, code)] = int(count)
    return allowed


def core_problems(allowed: dict[tuple[str, str], int]) -> list[str]:
    found: list[str] = []
    counted = core_counts()
    for key in sorted(set(counted) | set(allowed)):
        path, code = key
        have, limit = counted.get(key, []), allowed.get(key, 0)
        if len(have) > limit:
            found += [f"{path}:{f.line}: {f.code} {f.message}" for f in have[limit:]]
            if limit:
                found.append(f"{path}: {code}: {len(have)} found; the baseline allows {limit}")
        elif len(have) < limit:
            found.append(
                f"{relative(BASELINE)}: {path} {code} allows {limit} but {len(have)} remain; "
                "run --write-baseline to lower it"
            )
    return found


def write_baseline() -> None:
    lines = [
        f"{path} {code} {len(have)}"
        for (path, code), have in sorted(core_counts().items())
        if code in BASELINE_CODES
    ]
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if "--write-baseline" in sys.argv[1:]:
        write_baseline()
    failures = problems()
    if not failures:
        print("ok  pack functions take options by keyword and keep numbers, state and cases named")
        if CORE.is_dir():
            print(f"ok  core functions keep the shape rules; {relative(BASELINE)} lists older ones")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
