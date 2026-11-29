from collections.abc import Callable, Iterable, Mapping
from typing import Any

from motif.agent.bridge.contract import RequestRefused

MODULE = "bridge/rules.py"

ToolCheck = Callable[[Mapping[str, Any]], None]


def refusal(module: str, target: str, reason: str) -> RequestRefused:
    return RequestRefused(f"{module}: {target}: {reason}")


def require_fields(*names: str) -> ToolCheck:
    def check(declaration: Mapping[str, Any]) -> None:
        missing = sorted(name for name in names if not declaration.get(name))
        if missing:
            raise refusal(
                MODULE, "tools", f"'{declaration.get('type')}' needs {missing} to be allowed"
            )

    return check


def _allow(declaration: Mapping[str, Any]) -> None:
    return None


def allowed() -> ToolCheck:
    return _allow


def check_query(
    module: str, described: Mapping[str, Any], keys: frozenset[str] = frozenset()
) -> None:
    unknown = sorted({str(name) for name, _ in described.get("query") or ()} - keys)
    if unknown:
        raise refusal(module, "query", f"{unknown} are not allowed query parameters")


def checked_body(
    module: str,
    described: Mapping[str, Any],
    path_allowed: Callable[[str], bool],
    *,
    query_keys: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    if not path_allowed(described["path"]):
        raise refusal(module, "path", f"{described['method']} {described['path']} is not allowed")
    check_query(module, described, query_keys)
    body = described["body"]
    if not isinstance(body, dict):
        raise refusal(module, "body", "must be a JSON object")
    return body


def check_fields(module: str, body: Mapping[str, Any], keys: frozenset[str]) -> None:
    unknown = sorted(set(body) - keys)
    if unknown:
        raise refusal(module, "body", f"{unknown} are not allowed request fields")


def check_server_tools(
    module: str,
    declarations: Iterable[tuple[str, Mapping[str, Any]]],
    checks: Mapping[str, ToolCheck],
) -> None:
    for name, declaration in declarations:
        check = checks.get(name)
        if check is None:
            raise refusal(module, "tools", f"server tool '{name}' is not allowed")
        check(declaration)
