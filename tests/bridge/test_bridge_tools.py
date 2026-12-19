import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, cast

import pytest
from claude_agent_sdk import SdkMcpTool

from bridge_fakes import running
from tystio.agent.bridge.claude_agent import (
    claude_tools,
    matching,
    mcp_names,
    paths_inside,
    tool_gate,
)
from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.tools import ExternalToolRoute, ExternalTools, mediated_function
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.kernel.values import json_value
from tystio.agent.sdk import register


@register("mail", "send")
async def send_mail(to: str, subject: Annotated[str, "the subject line"], *, cc: int = 0) -> Any:
    """메일을 보낸다."""
    return {"to": to, "subject": subject, "cc": cc, "인사": "안녕"}


@register("mail", "echo")
async def echo(text: str) -> str:
    return text


def test_mcp_names_prefix_each_tool_with_its_server() -> None:
    assert mcp_names("mail", [send_mail, echo]) == {"mcp__mail__send_mail", "mcp__mail__echo"}


async def test_a_mediated_function_returns_text_or_json_and_counts_effects() -> None:
    async with running(registered=[send_mail, echo]) as ctx:
        send = mediated_function(ctx, send_mail)
        repeat = mediated_function(ctx, echo)
        assert send.__name__ == "send_mail"
        first = await send("a@example.com", "hi")
        second = await send(to="b@example.com", subject="yo", cc=2)
        assert await repeat(text="plain") == "plain"
    assert "안녕" in first
    assert json.loads(first) == {"to": "a@example.com", "subject": "hi", "cc": 0, "인사": "안녕"}
    assert json.loads(second)["cc"] == 2


@dataclass(frozen=True)
class Quote:
    amount: Decimal
    currency: str


@register(
    "quote",
    "price",
    encode=json_value,
    decode=lambda value: Quote(Decimal(value["amount"]), value["currency"]),
)
async def price(item: str) -> Quote:
    return Quote(Decimal("12.50"), "KRW")


@register("quote", "ratio", decode=lambda value: {"ratio": float(value["ratio"])})
async def ratio(item: str) -> Any:
    return {"ratio": "nan"}


async def test_a_mediated_function_returns_dataclass_and_decimal_results_as_json_values() -> None:
    async with running(registered=[price]) as ctx:
        answer = await mediated_function(ctx, price)(item="a")
    assert json.loads(answer) == {"amount": "12.50", "currency": "KRW"}


async def test_a_mediated_function_refuses_nan_rather_than_a_bare_token() -> None:
    async with running(registered=[ratio]) as ctx:
        with pytest.raises(ValueError, match=r"^bridge/tools.py: result: holds NaN or Infinity"):
            await mediated_function(ctx, ratio)(item="a")


def make_sdk_tool(name: str, description: str, schema: Any, handler: Any) -> SdkMcpTool[Any]:
    return SdkMcpTool(name=name, description=description, input_schema=schema, handler=handler)


async def test_claude_tools_describe_each_parameter_and_run_through_mediation() -> None:
    async with running(registered=[send_mail, echo]) as ctx:
        made = claude_tools(ctx, [send_mail, echo], make_sdk_tool)
        send, repeat = made
        assert (send.name, send.description) == ("send_mail", "메일을 보낸다.")
        assert (repeat.name, repeat.description) == ("echo", "echo")
        assert send.input_schema == {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string", "description": "the subject line"},
                "cc": {"type": "integer"},
            },
            "required": ["to", "subject"],
            "additionalProperties": False,
        }
        answer = await send.handler({"to": "a", "subject": "s"})
        assert await repeat.handler({"text": "hello"}) == {
            "content": [{"type": "text", "text": "hello"}]
        }
    [content] = answer["content"]
    assert content["type"] == "text"
    assert json.loads(content["text"])["to"] == "a"


async def test_a_tool_with_variadic_parameters_has_no_json_shape() -> None:
    @register("mail", "bulk")
    async def bulk(*addresses: str) -> str:
        return ""

    async with running(registered=[bulk]) as ctx:
        with pytest.raises(TypeError, match=r"^sdk/schema.py: bulk: parameter 'addresses'"):
            claude_tools(ctx, [bulk], make_sdk_tool)


@register("mail", "send")
async def send(to: str) -> str:
    return to


@register("notes", "send")
async def send_note(to: str) -> str:
    return to


@register("notes", "save_draft")
async def save_draft(text: str) -> str:
    return text


def test_two_tools_with_one_function_name_are_refused() -> None:
    with pytest.raises(ValueError, match=r"more than one tool is named \['send'\]"):
        mcp_names("mail", [send, send])


def test_route_names_are_the_encoded_canonical_names() -> None:
    assert mcp_names("tystio", [send_mail, send_note], names="route") == {
        "mcp__tystio__mail_send",
        "mcp__tystio__notes_send",
    }


def test_a_route_with_underscores_has_no_route_name() -> None:
    with pytest.raises(ValueError, match=r"route notes.save_draft has no reversible tool name"):
        mcp_names("tystio", [save_draft], names="route")


def test_an_unknown_naming_mode_is_refused() -> None:
    with pytest.raises(ValueError, match=r"names: 'module' must be 'function' or 'route'"):
        mcp_names("mail", [send_mail], names=cast(Any, "module"))


async def test_claude_tools_can_be_named_by_route() -> None:
    async with running(registered=[send_mail, send_note]) as ctx:
        mail, note = claude_tools(ctx, [send_mail, send_note], make_sdk_tool, names="route")
    assert (mail.name, note.name) == ("mail_send", "notes_send")
    assert cast(Any, note.input_schema)["required"] == ["to"]


def no_secrets(value: Any) -> None:
    if "secret" in json.dumps(value):
        raise RequestRefused("test: input: mentions a secret")


def builtins() -> ExternalTools:
    return ExternalTools(
        "claude-code", {"Read": no_secrets, "Bash": matching("command", r"ls( -l)?")}
    )


def pre_tool_use(name: str, tool_input: Any) -> dict[str, Any]:
    return {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": tool_input}


def decision_of(output: Any) -> tuple[str, str]:
    specific = output["hookSpecificOutput"]
    assert specific["hookEventName"] == "PreToolUse"
    return specific["permissionDecision"], specific["permissionDecisionReason"]


async def test_the_gate_allows_an_authorized_builtin_tool() -> None:
    tools = builtins()
    async with running(*tools.providers) as ctx:
        gate = tool_gate(ctx, tools)
        allowed = await gate(pre_tool_use("Read", {"file_path": "/a"}), "id-1", None)
        listed = await gate(pre_tool_use("Bash", {"command": "ls -l"}), "id-2", None)
    assert decision_of(allowed) == (
        "allow",
        "bridge/claude_agent.py: tools: authorized as invoke:claude-code.Read",
    )
    assert decision_of(listed)[0] == "allow"


async def test_the_gate_denies_with_the_reason_from_the_check() -> None:
    tools = builtins()
    async with running(*tools.providers) as ctx:
        gate = tool_gate(ctx, tools)
        secret = await gate(pre_tool_use("Read", {"file_path": "/secret"}), None, None)
        command = await gate(pre_tool_use("Bash", {"command": "rm -rf /"}), None, None)
    assert decision_of(secret) == (
        "deny",
        "bridge/claude_agent.py: tools: 'Read' is not authorized "
        "(RequestRefused: test: input: mentions a secret)",
    )
    assert decision_of(command) == (
        "deny",
        "bridge/claude_agent.py: tools: 'Bash' is not authorized (RequestRefused: "
        "bridge/claude_agent.py: input: 'command' does not match the allowed pattern)",
    )


async def test_the_gate_denies_a_tool_without_a_registered_check() -> None:
    tools = builtins()
    async with running(*tools.providers) as ctx:
        output = await tool_gate(ctx, tools)(pre_tool_use("WebFetch", {"url": "x"}), None, None)
    decision, reason = decision_of(output)
    assert decision == "deny"
    assert reason == (
        "bridge/claude_agent.py: tools: 'WebFetch' is not authorized "
        "(MediationDenied: unregistered_operation)"
    )


async def test_the_gate_allows_a_tool_that_is_mediated_elsewhere() -> None:
    tools = builtins()
    async with running(*tools.providers) as ctx:
        gate = tool_gate(ctx, tools, mediated=mcp_names("mail", [send_mail]))
        output = await gate(pre_tool_use("mcp__mail__send_mail", {}), None, None)
    assert decision_of(output) == (
        "allow",
        "bridge/claude_agent.py: tools: 'mcp__mail__send_mail' is mediated by ctx.call",
    )


@pytest.mark.parametrize(
    "input_data",
    [
        None,
        {"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {}},
        {"hook_event_name": "PreToolUse", "tool_name": "", "tool_input": {}},
        {"hook_event_name": "PreToolUse", "tool_name": 3, "tool_input": {}},
        {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": "x"},
    ],
)
async def test_the_gate_denies_anything_but_a_pre_tool_use_call(input_data: Any) -> None:
    tools = builtins()
    async with running(*tools.providers) as ctx:
        output = await tool_gate(ctx, tools)(input_data, None, None)
    assert decision_of(output) == (
        "deny",
        "bridge/claude_agent.py: hook: expected a PreToolUse tool call",
    )


def test_paths_inside_allows_only_absolute_paths_under_the_root(tmp_path: Path) -> None:
    root = tmp_path / "work"
    (root / "sub").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "escape").symlink_to(outside)
    check = paths_inside(root, "file_path", "target")
    check({"file_path": str(root / "sub" / "a.txt"), "target": str(root)})
    for value, message in [
        ("relative/a.txt", "'file_path' must be an absolute path"),
        (None, "'file_path' must be an absolute path"),
        (str(root / ".." / "outside" / "a"), "is outside"),
        (str(root / "escape" / "a"), "is outside"),
        ("/etc/passwd", "is outside"),
    ]:
        with pytest.raises(RequestRefused, match=r"^bridge/claude_agent.py: input: .*" + message):
            check({"file_path": value, "target": str(root)})
    with pytest.raises(RequestRefused, match="'target' must be an absolute path"):
        check({"file_path": str(root / "a")})


def test_paths_inside_refuses_a_check_that_names_no_field(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"^bridge/claude_agent.py: paths_inside: name at least"):
        paths_inside(tmp_path)
    with pytest.raises(ValueError, match=r"^bridge/claude_agent.py: paths_inside: must be a non-"):
        paths_inside(tmp_path, "file_path", " ")


def test_matching_needs_a_full_match_of_a_text_value() -> None:
    check = matching("command", r"git (status|diff)")
    check({"command": "git status"})
    for value in ("git status; rm -rf /", "git", 5, None):
        with pytest.raises(RequestRefused, match="'command' does not match the allowed pattern"):
            check({"command": value})


def test_external_tools_name_one_invoke_route_per_check() -> None:
    tools = builtins()
    assert tools.route("Read") == (OperationKind.INVOKE, "claude-code", "Read")
    assert [provider.route for provider in tools.providers] == [
        (OperationKind.INVOKE, "claude-code", "Read"),
        (OperationKind.INVOKE, "claude-code", "Bash"),
    ]
    with pytest.raises(ValueError, match=r"^bridge/tools.py: resource: must be a non-empty string"):
        ExternalTools("", {})


async def test_an_external_tool_route_authorizes_only_json_objects() -> None:
    seen: list[Any] = []
    route = ExternalToolRoute((OperationKind.INVOKE, "r", "a"), seen.append)
    answer = await route.adapter(b'{"x": 1}', cast(Any, None))
    assert json.loads(answer) == {"authorized": True}
    assert seen == [{"x": 1}]
    with pytest.raises(ValueError, match=r"^bridge/tools.py: input: must be a JSON object"):
        await route.adapter(b"[1]", cast(Any, None))
    assert seen == [{"x": 1}]
