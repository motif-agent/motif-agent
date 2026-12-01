import inspect
import re
import typing
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NotRequired, TypedDict, cast

from motif.agent.bridge.rules import ToolCheck, refusal
from motif.agent.bridge.tools import ExternalTools, MediatedContext, MediatedTool, mediated_function
from motif.agent.core.mediation.kernel import MediationDenied

MODULE = "bridge/claude_agent.py"
PRE_TOOL_USE = "PreToolUse"
DESCRIBABLE = frozenset({inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY})

McpHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
HookGate = Callable[[Any, str | None, Any], Awaitable[Any]]


def _name_of(tool: MediatedTool) -> str:
    return tool.implementation.__name__


def mcp_names(server: str, tools: Iterable[MediatedTool]) -> frozenset[str]:
    return frozenset(f"mcp__{server}__{_name_of(tool)}" for tool in tools)


def _input_schema(function: Callable[..., Any]) -> Any:
    hints = typing.get_type_hints(function, include_extras=True)
    fields: dict[str, Any] = {}
    for name, parameter in inspect.signature(function).parameters.items():
        if parameter.kind not in DESCRIBABLE:
            raise ValueError(
                f"{MODULE}: tools: '{function.__name__}' parameter '{name}' has no JSON shape"
            )
        hint = hints.get(name, Any)
        optional = parameter.default is not inspect.Parameter.empty
        fields[name] = cast(Any, NotRequired)[hint] if optional else hint
    return cast(Any, TypedDict)(f"{function.__name__}_input", fields)


def _handler(run: Callable[..., Awaitable[str]]) -> McpHandler:
    async def handle(arguments: dict[str, Any]) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": await run(**arguments)}]}

    return handle


def claude_tools[T](
    ctx: MediatedContext,
    tools: Sequence[MediatedTool],
    make: Callable[[str, str, Any, McpHandler], T],
) -> list[T]:
    made: list[T] = []
    for tool in tools:
        schema = _input_schema(tool.implementation)
        description = inspect.getdoc(tool.implementation) or _name_of(tool)
        made.append(
            make(_name_of(tool), description, schema, _handler(mediated_function(ctx, tool)))
        )
    return made


def _decision(decision: str, reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": PRE_TOOL_USE,
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _tool_use(input_data: Any) -> tuple[str, Mapping[str, Any]] | None:
    if not isinstance(input_data, Mapping) or input_data.get("hook_event_name") != PRE_TOOL_USE:
        return None
    name, tool_input = input_data.get("tool_name"), input_data.get("tool_input")
    if not isinstance(name, str) or not name or not isinstance(tool_input, Mapping):
        return None
    return name, tool_input


def tool_gate(
    ctx: MediatedContext, builtins: ExternalTools, *, mediated: frozenset[str] = frozenset()
) -> HookGate:
    async def gate(input_data: Any, tool_use_id: str | None, context: Any) -> Any:
        tool_use = _tool_use(input_data)
        if tool_use is None:
            return _decision("deny", f"{MODULE}: hook: expected a PreToolUse tool call")
        name, tool_input = tool_use
        if name in mediated:
            return _decision("allow", f"{MODULE}: tools: '{name}' is mediated by ctx.call")
        try:
            await builtins.authorize(ctx, name, tool_input)
        except Exception as error:
            told = error.reason if isinstance(error, MediationDenied) else error
            reason = f"{type(error).__name__}: {told}"
            return _decision("deny", f"{MODULE}: tools: '{name}' is not authorized ({reason})")
        kind, resource, action = builtins.route(name)
        return _decision("allow", f"{MODULE}: tools: authorized as {kind}:{resource}.{action}")

    return gate


def paths_inside(root: str | Path, *fields: str) -> ToolCheck:
    base = Path(root).resolve()

    def check(tool_input: Mapping[str, Any]) -> None:
        for field in fields:
            value = tool_input.get(field)
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise refusal(MODULE, "input", f"'{field}' must be an absolute path")
            if not Path(value).resolve().is_relative_to(base):
                raise refusal(MODULE, "input", f"'{field}' {value} is outside {base}")

    return check


def matching(field: str, pattern: str) -> ToolCheck:
    expression = re.compile(pattern)

    def check(tool_input: Mapping[str, Any]) -> None:
        value = tool_input.get(field)
        if not isinstance(value, str) or expression.fullmatch(value) is None:
            raise refusal(MODULE, "input", f"'{field}' does not match the allowed pattern")

    return check
