import ast
import builtins
import html
import re
import warnings
from decimal import Decimal
from pathlib import Path

import pytest

import workspace

REQUIRES_PACKS = pytest.mark.skipif(
    not workspace.pack_projects(Path(__file__).resolve().parents[2]),
    reason="no packs/ in this repository",
)

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ("guide/content/en/pack-reference.html", "guide/content/ko/pack-reference.html")
FENCE = re.compile(
    r'<pre class="code" data-language="python" tabindex="0"><code>(.*?)</code></pre>', re.DOTALL
)
CLAIM = re.compile(r"^(?P<code>.*?\S)\s+# (?P<claim>.+)$")
CHECKED_CLAIMS = 34


def fences(name: str) -> list[str]:
    guide = (ROOT / name).read_text(encoding="utf-8")
    return [html.unescape(code) for code in FENCE.findall(guide)]


def without_comments(code: str) -> str:
    return "\n".join(line.split("  # ")[0].rstrip() for line in code.splitlines())


def claims(code: str) -> dict[int, str]:
    found = {}
    for number, line in enumerate(code.splitlines(), start=1):
        match = CLAIM.match(line)
        if match is not None:
            found[number] = match["claim"]
    return found


def expected_value(claim: str) -> tuple[bool, object]:
    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        try:
            return True, eval(claim, {"Decimal": Decimal})
        except (SyntaxError, SyntaxWarning, NameError, TypeError):
            return False, None


def dotted(node: ast.Attribute) -> list[str] | None:
    names: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        names.insert(0, current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    return [current.id, *names]


def unresolved(statement: ast.stmt, namespace: dict[str, object]) -> list[str]:
    missing = []
    for node in ast.walk(statement):
        chain = dotted(node) if isinstance(node, ast.Attribute) else None
        if chain is None or chain[0] not in namespace:
            continue
        target = namespace[chain[0]]
        for name in chain[1:]:
            if not hasattr(target, name):
                missing.append(".".join(chain))
                break
            target = getattr(target, name)
    return missing


def free_names(statement: ast.stmt, namespace: dict[str, object]) -> set[str]:
    loaded = {
        node.id
        for node in ast.walk(statement)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    return {name for name in loaded if name not in namespace and not hasattr(builtins, name)}


def runnable(statement: ast.stmt, namespace: dict[str, object]) -> bool:
    if not isinstance(statement, ast.Expr | ast.Assign):
        return False
    if any(isinstance(node, ast.Await) for node in ast.walk(statement)):
        return False
    return not free_names(statement, namespace)


def run_guide(name: str) -> int:
    namespace: dict[str, object] = {"__name__": "pack_guide"}
    checked = 0
    for code in fences(name):
        tree = ast.parse(code)
        notes = claims(code)
        for statement in tree.body:
            where = f"{name}: {ast.unparse(statement)[:60]}"
            if isinstance(statement, ast.Import | ast.ImportFrom):
                exec(compile(ast.Module([statement], []), name, "exec"), namespace)
                continue
            assert unresolved(statement, namespace) == [], where
            if not runnable(statement, namespace):
                continue
            if isinstance(statement, ast.Assign):
                exec(compile(ast.Module([statement], []), name, "exec"), namespace)
                continue
            assert isinstance(statement, ast.Expr)
            actual = eval(compile(ast.Expression(statement.value), name, "eval"), namespace)
            known, expected = expected_value(notes.get(statement.lineno, ""))
            if known:
                assert actual == expected, where
                checked += 1
    return checked


@REQUIRES_PACKS
@pytest.mark.parametrize("name", GUIDES)
def test_every_pack_guide_name_resolves_and_every_shown_value_is_what_the_code_returns(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DART_API_KEY", "guide-key")
    for variable in ("ECOS_API_KEY", "KOSIS_API_KEY", "DATA_GO_KR_SERVICE_KEY"):
        monkeypatch.setenv(variable, "guidekey")
    assert run_guide(name) == CHECKED_CLAIMS


def test_the_pack_guides_share_their_code() -> None:
    english, korean = ([without_comments(code) for code in fences(name)] for name in GUIDES)
    assert english == korean
