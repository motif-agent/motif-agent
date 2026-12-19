"""Check the rule data of regulation-based packs (see CONTRIBUTING.ko.md)."""

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

from workspace import ROOT, PackProject, Rule, pack_projects, rule_table

RULES_FOLDER = "_rules"
YEAR = re.compile(r"y[0-9]{4}")
RULE_ID = re.compile(r"[a-z][a-z0-9_]*")
ARTICLE = re.compile(r"제[0-9]+조")
REQUIRED = ("id", "term", "source", "effective")
DATA_STATEMENTS = (ast.ImportFrom, ast.Assign, ast.AnnAssign)
DATA_SOURCES = frozenset({"datetime", "decimal", "tystio"})
LOGIC_NODES = (
    ast.Lambda,
    ast.IfExp,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.Compare,
    ast.BoolOp,
    ast.NamedExpr,
    ast.Await,
    ast.Yield,
    ast.YieldFrom,
)


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _docstring_only(tree: ast.Module) -> bool:
    return len(tree.body) == 1 and _is_docstring(tree.body[0])


def _data_import(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.ImportFrom)
        and node.level == 0
        and (node.module or "").split(".")[0] in DATA_SOURCES
    )


def _imported(tree: ast.Module) -> frozenset[str]:
    return frozenset(
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    )


def _statement_problems(where: str, tree: ast.Module) -> Iterator[str]:
    imported = _imported(tree)
    for index, node in enumerate(tree.body):
        if index == 0 and _is_docstring(node):
            continue
        if not isinstance(node, DATA_STATEMENTS):
            yield f"{where}:{node.lineno}: rule modules hold data only, not {type(node).__name__}"
            continue
        if isinstance(node, ast.ImportFrom) and not _data_import(node):
            yield f"{where}:{node.lineno}: rule modules import only from datetime, decimal, tystio"
            continue
        for inner in ast.walk(node):
            if isinstance(inner, LOGIC_NODES):
                yield f"{where}:{inner.lineno}: rule modules hold no {type(inner).__name__}"
            elif isinstance(inner, ast.Call) and not (
                isinstance(inner.func, ast.Name) and inner.func.id in imported
            ):
                yield f"{where}:{inner.lineno}: rule modules call only the names they import"


def _text(call: ast.Call, name: str) -> str | None:
    for keyword in call.keywords:
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return value.value
    return None


def rule_items(tree: ast.Module) -> Iterator[ast.Call]:
    """Every call that builds a rule item: a constructor given ``id=``."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and any(k.arg == "id" for k in node.keywords):
            yield node


def _item_problems(where: str, item: ast.Call) -> Iterator[str]:
    given = {keyword.arg for keyword in item.keywords}
    missing = [name for name in REQUIRED if name not in given]
    if missing:
        yield f"{where}:{item.lineno}: a rule item needs {', '.join(missing)}"
        return
    rule_id, term, source = (_text(item, name) for name in ("id", "term", "source"))
    if rule_id is None or not RULE_ID.fullmatch(rule_id):
        yield f"{where}:{item.lineno}: id must be ASCII snake_case text"
    if not term:
        yield f"{where}:{item.lineno}: term must be the source-language term as text"
    if source is None or not ARTICLE.search(source):
        yield f"{where}:{item.lineno}: source must cite an article (제N조)"


def _folder_problems(rules: Path, root: Path) -> Iterator[str]:
    for path in sorted(rules.iterdir()):
        where = path.relative_to(root).as_posix()
        if path.name in {"__init__.py", "__pycache__"}:
            continue
        if not path.is_dir() or not YEAR.fullmatch(path.name):
            yield f"{where}: {RULES_FOLDER} holds __init__.py and y<year> folders only"
            continue
        for inner in sorted(path.iterdir()):
            if inner.is_dir() and inner.name != "__pycache__":
                where = inner.relative_to(root).as_posix()
                yield f"{where}: a year folder holds modules only, not folders"
        init = path / "__init__.py"
        if not init.is_file() or not _docstring_only(ast.parse(init.read_text("utf-8"))):
            yield f"{where}/__init__.py: must exist and hold a docstring only"


def problems(project: PackProject, root: Path = ROOT) -> Iterator[str]:
    rules = project.source / RULES_FOLDER
    if not rules.is_dir():
        return
    yield from _folder_problems(rules, root)
    seen: dict[str, str] = {}
    for path in sorted(rules.glob("y*/*.py")):
        if path.name == "__init__.py":
            continue
        where = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text("utf-8"))
        yield from _statement_problems(where, tree)
        for item in rule_items(tree):
            yield from _item_problems(where, item)
            rule_id = _text(item, "id")
            if rule_id is not None and rule_id in seen:
                yield f"{where}:{item.lineno}: id {rule_id!r} is also used in {seen[rule_id]}"
            if rule_id is not None:
                seen.setdefault(rule_id, where)
    tests = "\n".join(p.read_text("utf-8") for p in sorted(project.tests.glob("test_*.py")))
    for rule_id in seen:
        if f'"{rule_id}"' not in tests:
            yield f"{project.name}: rule {rule_id!r} has no test naming it"


RULES = (
    Rule(
        "RUL101",
        "`_rules` 폴더",
        "`__init__.py`와 `y<네 자리 연도>` 폴더 밖의 항목이 있거나, 연도 폴더 안에 폴더가 있음",
    ),
    Rule(
        "RUL102",
        "연도 폴더의 `__init__.py`",
        "없거나 docstring 밖의 문장이 있음",
    ),
    Rule(
        "RUL103",
        "연도 폴더의 모듈",
        "docstring, `from` import, 대입 밖의 문장(`import`, 함수·클래스 정의, `if`·반복문, "
        "식 문장)이 있거나, 조건식, 비교, `and`·`or`, 컴프리헨션, `lambda`가 있음",
    ),
    Rule(
        "RUL104",
        "연도 폴더의 모듈",
        "`datetime`·`decimal`·`tystio` 밖에서 import하거나, 그 모듈이 import한 이름 밖의 것을 "
        "부름(`open()`, `date.today()` 등)",
    ),
    Rule(
        "RUL105",
        "규칙 항목(`id=`를 받는 생성자 호출)",
        "`id`(ASCII snake_case 문자열), `term`(비지 않은 원어 문자열), `source`(`제N조`를 "
        "담은 문자열), `effective` 중 빠진 것이 있거나 꼴이 틀림",
    ),
    Rule(
        "RUL106",
        "규칙 id",
        "팩 안에서 겹치거나, 팩 `tests/` 바로 아래 `test_*.py` 어디에도 따옴표로 둘러싼 "
        '그대로(`"<id>"`) 나오지 않음',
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
    projects = [
        project for project in pack_projects(ROOT) if (project.source / RULES_FOLDER).is_dir()
    ]
    found = [problem for project in projects for problem in problems(project, ROOT)]
    for problem in found:
        print(f"FAIL {problem}", file=sys.stderr)
    if not found:
        names = ", ".join(project.name for project in projects) or "no pack"
        print(f"ok  rule data is data only, cites articles and is tested ({names})")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
