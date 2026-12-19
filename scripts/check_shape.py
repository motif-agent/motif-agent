"""Check the shape of pack functions: arguments, results, policy numbers, state and branches."""

import argparse
import ast
import io
import re
import sys
import tokenize
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from workspace import ROOT, Rule, pack_code, rule_table

CORE = ROOT / "src" / "tystio" / "agent"
CORE_CODES = frozenset({"TYS104", "TYS105", "TYS106", "TYS108"})
POLICY_WORDS = frozenset(
    "timeout timeouts deadline retry retries attempts limit limits max capacity "
    "delay backoff interval ttl seconds bytes".split()
)
MAX_TUPLE_ITEMS = 2
MAX_STRING_STATES = 2
MAX_LOOP_NAMES = 10
MAX_CHAIN = 4
NOQA = re.compile(r"#\s*noqa(?::\s*(?P<codes>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*))?(?P<rest>.*)")
NUMBER_WORDS = frozenset(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy "
    "eighty ninety hundred thousand million billion".split()
)
type Function = ast.FunctionDef | ast.AsyncFunctionDef
type Aliases = dict[str, ast.expr]
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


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
            "TYS101",
            f"{function.name}: an argument with a default is positional; put it after *",
        )


def tuple_items(annotation: ast.expr | None, aliases: Aliases) -> Iterator[ast.Subscript]:
    if isinstance(annotation, ast.BinOp):
        yield from tuple_items(annotation.left, aliases)
        yield from tuple_items(annotation.right, aliases)
    elif isinstance(annotation, ast.Name) and annotation.id in aliases:
        yield from tuple_items(
            aliases[annotation.id],
            {name: value for name, value in aliases.items() if name != annotation.id},
        )
    elif isinstance(annotation, ast.Subscript) and getattr(annotation.value, "id", "") == "tuple":
        yield annotation


def mixed_kinds(items: list[ast.expr]) -> bool:
    return len({ast.dump(item) for item in items}) > 1


def fixed_tuples(function: Function, aliases: Aliases) -> Iterator[Finding]:
    for found in tuple_items(function.returns, aliases):
        items = found.slice.elts if isinstance(found.slice, ast.Tuple) else [found.slice]
        variable = any(isinstance(i, ast.Constant) and i.value is Ellipsis for i in items)
        if not variable and len(items) > MAX_TUPLE_ITEMS and mixed_kinds(items):
            yield Finding(
                function.lineno,
                "TYS102",
                f"{function.name}: returns {len(items)} values of different kinds; "
                "return a frozen dataclass",
            )


def type_aliases(tree: ast.Module) -> Aliases:
    found: Aliases = {}
    for node in tree.body:
        if isinstance(node, ast.TypeAlias) and isinstance(node.name, ast.Name):
            found[node.name.id] = node.value
        elif (
            isinstance(node, ast.Assign | ast.AnnAssign)
            and node.value is not None
            and isinstance(node.value, ast.Subscript | ast.BinOp)
        ):
            for name in assigned(node):
                found[name] = node.value
    return found


def own_nodes(node: ast.AST) -> Iterator[ast.AST]:
    if isinstance(node, FUNCTIONS):
        return
    yield node
    for child in ast.iter_child_nodes(node):
        yield from own_nodes(child)


def body_nodes(function: Function) -> Iterator[ast.AST]:
    for statement in function.body:
        yield from own_nodes(statement)


def is_number(node: ast.expr | None) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        node = node.operand
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, int | float)
        and not isinstance(node.value, bool)
    )


def names_a_policy(name: str | None) -> bool:
    return name is not None and not POLICY_WORDS.isdisjoint(name.lower().split("_"))


def defaults_by_name(function: Function) -> Iterator[tuple[ast.arg, ast.expr | None]]:
    positional = [*function.args.posonlyargs, *function.args.args]
    yield from zip(
        positional[len(positional) - len(function.args.defaults) :],
        function.args.defaults,
        strict=True,
    )
    yield from zip(function.args.kwonlyargs, function.args.kw_defaults, strict=True)


def keyword_numbers(owner: str, nodes: Iterable[ast.AST]) -> Iterator[Finding]:
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if names_a_policy(keyword.arg) and is_number(keyword.value):
                yield Finding(
                    keyword.value.lineno,
                    "TYS103",
                    f"{owner}: {keyword.arg}= takes a bare number; name it as a module constant",
                )


def policy_numbers(function: Function) -> Iterator[Finding]:
    for argument, default in defaults_by_name(function):
        if names_a_policy(argument.arg) and is_number(default):
            yield Finding(
                argument.lineno,
                "TYS103",
                f"{function.name}: the default of {argument.arg} is a bare number; "
                "name it as a DEFAULT_ or MAX_ constant",
            )
    yield from keyword_numbers(function.name, body_nodes(function))


def outer_policy_numbers(tree: ast.Module) -> Iterator[Finding]:
    """Policy keywords outside function bodies: at module and class level and in decorators."""
    decorators = (
        inner
        for node in ast.walk(tree)
        if isinstance(node, FUNCTIONS)
        for decorator in node.decorator_list
        for inner in ast.walk(decorator)
    )
    yield from keyword_numbers("<module>", own_nodes(tree))
    yield from keyword_numbers("<decorator>", decorators)


def subject_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        owner = subject_name(node.value)
        return None if owner is None else f"{owner}.{node.attr}"
    return None


def strings_in(node: ast.expr | ast.pattern) -> Iterator[str]:
    if isinstance(node, ast.Tuple | ast.Set | ast.List):
        for item in node.elts:
            yield from strings_in(item)
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.MatchValue):
        yield from strings_in(node.value)
    elif isinstance(node, ast.MatchOr):
        for pattern in node.patterns:
            yield from strings_in(pattern)


def compared_strings(node: ast.AST) -> Iterator[tuple[str, str]]:
    if isinstance(node, ast.Match):
        subject = subject_name(node.subject)
        if subject is not None:
            for case in node.cases:
                yield from ((subject, text) for text in strings_in(case.pattern))
        return
    if not isinstance(node, ast.Compare):
        return
    operands = [node.left, *node.comparators]
    for left, operator, right in zip(operands, node.ops, operands[1:], strict=False):
        subject = subject_name(left)
        if subject is not None:
            yield from ((subject, text) for text in strings_in(right))
        reversed_subject = subject_name(right)
        if reversed_subject is not None and isinstance(operator, ast.Eq | ast.NotEq):
            yield from ((reversed_subject, text) for text in strings_in(left))


def string_states(function: Function) -> Iterator[Finding]:
    seen: dict[str, set[str]] = {}
    for node in body_nodes(function):
        for name, text in compared_strings(node):
            seen.setdefault(name, set()).add(text)
    for name, values in sorted(seen.items()):
        if len(values) > MAX_STRING_STATES:
            yield Finding(
                function.lineno,
                "TYS104",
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
            "TYS105",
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
            "TYS106",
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
                    node.lineno, "TYS108", f"{name} names a number; name what the number means"
                )


CHECKS = (positional_defaults, policy_numbers, string_states, loop_names, chains)


def public_functions(tree: ast.Module) -> Iterator[Function]:
    for node in tree.body:
        scope = node.body if isinstance(node, ast.ClassDef) else [node]
        for member in scope:
            if isinstance(member, FUNCTIONS) and not member.name.startswith("_"):
                yield member


def findings(tree: ast.Module, *, public: bool = True) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, FUNCTIONS):
            for check in CHECKS:
                yield from check(node)
    if public:
        aliases = type_aliases(tree)
        for function in public_functions(tree):
            yield from fixed_tuples(function, aliases)
    yield from outer_policy_numbers(tree)
    yield from number_names(tree)


def directives(source: str) -> dict[int, frozenset[str]]:
    found: dict[int, frozenset[str]] = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        match = NOQA.match(token.string) if token.type == tokenize.COMMENT else None
        if match is not None:
            found[token.start[0]] = frozenset(re.split(r"\s*,\s*", match.group("codes") or ""))
    return found


def problems_in(path: Path, codes: frozenset[str] | None = None) -> Iterator[str]:
    source = path.read_text(encoding="utf-8")
    noqa = directives(source)
    public = not path.name.startswith("_") or path.name == "__init__.py"
    for finding in sorted(findings(ast.parse(source), public=public), key=lambda f: f.line):
        if (codes is None or finding.code in codes) and finding.code not in noqa.get(
            finding.line, frozenset()
        ):
            yield f"{relative(path)}:{finding.line}: {finding.code} {finding.message}"


def problems() -> list[str]:
    found: list[str] = []
    for directory in pack_code(ROOT):
        for path in sorted(directory.rglob("*.py")):
            found += problems_in(path)
    if CORE.is_dir():
        for path in sorted(CORE.rglob("*.py")):
            found += problems_in(path, CORE_CODES)
    return found


RULES = (
    Rule(
        "TYS101",
        "팩 소스",
        "위치 인자에 기본값이 있음",
    ),
    Rule(
        "TYS102",
        "팩 소스",
        "공개 모듈의 공개 함수·메서드(이름이 `_`로 시작하지 않고 다른 함수 안에 있지 않음)의 "
        "반환 타입 `tuple[...]`이 항목 3개 이상이고 항목의 타입이 모두 같지는 않음. 같은 "
        "모듈의 타입 별칭(`type X = tuple[...]`, `X = tuple[...]`)은 풀어서 봄. `tuple[X, "
        "...]`, `tuple[int, int, int]`, `_`로 시작하는 모듈은 통과",
    ),
    Rule(
        "TYS103",
        "팩 소스(함수 본문, 모듈·클래스 본문, 데코레이터)",
        "이름을 `_`로 나눈 낱말에 `POLICY_WORDS`(`timeout`, `deadline`, `retries`, "
        "`attempts`, `limit`, `max`, `capacity`, `delay`, `backoff`, `interval`, `ttl`, "
        "`seconds`, `bytes` 등)가 있는 매개변수의 기본값, 또는 그런 이름의 키워드 인자에 "
        "숫자 리터럴(부호 포함)을 씀. 그 밖의 숫자(인덱스, `months * 12`)는 검사하지 않음",
    ),
    Rule(
        "TYS104",
        "코어 `src/tystio/agent`, 팩 소스",
        "한 함수에서 같은 이름이나 속성(`x`, `x.kind`)을 서로 다른 문자열 3개 이상과 비교함. "
        '`==`·`!=`(어느 쪽에 있든), `x in ("a", "b")`, `match x`의 `case "a"`를 셈. '
        '`"a" in x`(키 확인)는 세지 않음',
    ),
    Rule(
        "TYS105",
        "코어 `src/tystio/agent`, 팩 소스",
        "루프 안에서 값이 바뀌는 이름이 10개 초과",
    ),
    Rule(
        "TYS106",
        "코어 `src/tystio/agent`, 팩 소스",
        '`if`/`elif` 사슬, 또는 `else` 없이 같은 값을 `x[...]`, `x.get(...)`, `"키" in '
        "x`로 시험하는 `if`가 5번 이상 이어짐",
    ),
    Rule(
        "TYS108",
        "코어 `src/tystio/agent`, 팩 소스",
        "숫자 값을 가진 대문자 상수의 이름이 숫자 낱말로만 됨(`TWELVE`, `ONE_HUNDRED`)",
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
        print("ok  pack functions take options by keyword and name policy numbers and states")
        if CORE.is_dir():
            print("ok  core functions keep the state, branch and constant name rules")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
