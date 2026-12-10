"""Check the rule data of regulation-based packs: _rules/y<year>/<topic>.py (see CONTRIBUTING)."""

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

from workspace import ROOT, PackProject, pack_projects

RULES = "_rules"
YEAR = re.compile(r"y[0-9]{4}")
RULE_ID = re.compile(r"[a-z][a-z0-9_]*")
ARTICLE = re.compile(r"제[0-9]+조")
REQUIRED = ("id", "term", "source", "effective")
DATA_STATEMENTS = (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign)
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
EFFECT_CALLS = frozenset(
    {"open", "print", "input", "eval", "exec", "compile", "__import__", "getattr", "setattr"}
)


def _docstring_only(tree: ast.Module) -> bool:
    return all(
        isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) for node in tree.body
    )


def _statement_problems(where: str, tree: ast.Module) -> Iterator[str]:
    for index, node in enumerate(tree.body):
        is_docstring = index == 0 and isinstance(node, ast.Expr)
        if not is_docstring and not isinstance(node, DATA_STATEMENTS):
            yield f"{where}:{node.lineno}: rule modules hold data only, not {type(node).__name__}"
            continue
        for inner in ast.walk(node):
            if isinstance(inner, LOGIC_NODES):
                yield f"{where}:{inner.lineno}: rule modules hold no {type(inner).__name__}"
            elif isinstance(inner, ast.Call) and _called(inner) in EFFECT_CALLS:
                yield f"{where}:{inner.lineno}: rule modules do no input or output"


def _called(call: ast.Call) -> str:
    function = call.func
    if isinstance(function, ast.Attribute):
        return function.attr
    return function.id if isinstance(function, ast.Name) else ""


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
            yield f"{where}: {RULES} holds __init__.py and y<year> folders only"
            continue
        init = path / "__init__.py"
        if not init.is_file() or not _docstring_only(ast.parse(init.read_text("utf-8"))):
            yield f"{where}/__init__.py: must exist and hold a docstring only"


def problems(project: PackProject, root: Path = ROOT) -> Iterator[str]:
    rules = project.source / RULES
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


def main() -> int:
    projects = [project for project in pack_projects(ROOT) if (project.source / RULES).is_dir()]
    found = [problem for project in projects for problem in problems(project, ROOT)]
    for problem in found:
        print(f"FAIL {problem}", file=sys.stderr)
    if not found:
        names = ", ".join(project.name for project in projects) or "no pack"
        print(f"ok  rule data is data only, cites articles and is tested ({names})")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
