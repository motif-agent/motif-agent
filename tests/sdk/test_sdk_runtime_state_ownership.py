import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "motif" / "agent"
OWNERS = frozenset(
    {
        SOURCE / "sdk" / "execution" / "runtime.py",
        SOURCE / "sdk" / "execution" / "services.py",
    }
)
STATE = frozenset(
    {
        "agent_scope",
        "disclosure",
        "label_issuer",
        "receipt_issuer",
        "registry",
        "runs",
        "security",
        "source_labels",
    }
)


def names_a_runtime(node: ast.expr) -> bool:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id == "services_of"
    if isinstance(node, ast.Attribute):
        return node.attr == "services"
    return isinstance(node, ast.Name) and node.id == "services"


def reaches_state(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr in STATE and names_a_runtime(node.value)


def reaches() -> list[str]:
    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        if path in OWNERS:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Attribute)
                and node.attr in STATE
                and names_a_runtime(node.value)
            ):
                found.append(f"{path.relative_to(SOURCE)}:{node.lineno}: {node.attr}")
    return found


def test_only_the_runtime_and_its_services_touch_their_inner_parts() -> None:
    assert reaches() == []


def test_the_check_sees_a_reach_into_the_runtime() -> None:
    tree = ast.parse("frame.services.runs.open_runs.retire(key)\nservices_of(runtime).security")
    reached = [
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and reaches_state(node)
    ]
    assert sorted(reached) == ["runs", "security"]
