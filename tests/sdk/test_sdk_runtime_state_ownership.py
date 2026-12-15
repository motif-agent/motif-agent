import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "motif" / "agent"
OWNER = SOURCE / "sdk" / "execution" / "runtime.py"
STATE = frozenset({"_runs", "_security", "_http_providers"})


def names_a_runtime(node: ast.expr) -> bool:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id == "runtime_of"
    if isinstance(node, ast.Attribute):
        return node.attr.endswith("runtime")
    return isinstance(node, ast.Name) and node.id.endswith("runtime")


def reaches_state(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr in STATE and names_a_runtime(node.value)


def reaches() -> list[str]:
    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        if path == OWNER:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Attribute)
                and node.attr in STATE
                and names_a_runtime(node.value)
            ):
                found.append(f"{path.relative_to(SOURCE)}:{node.lineno}: {node.attr}")
    return found


def test_only_the_runtime_touches_its_run_and_security_state() -> None:
    assert reaches() == []


def test_the_check_sees_a_reach_into_the_runtime() -> None:
    tree = ast.parse("ctx._runtime._runs.open_runs.retire(key)\nruntime_of(ctx)._security")
    reached = [
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and reaches_state(node)
    ]
    assert sorted(reached) == ["_runs", "_security"]
