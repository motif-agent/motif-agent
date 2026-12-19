import json
from typing import Any

import httpx2
import pytest
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.test import TestModel

from block_fakes import EventLog, running
from bridge_fakes import Upstream
from tystio.agent.bridge.pydantic_ai import openai_provider, pydantic_tools
from tystio.agent.bridge.transport import MediatedHttp
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.sdk import SdkError, register

API = "https://api.openai.com"
CALL = {"to": "a@example.com", "subject": "hi"}

sent: list[str] = []


@register("mail", "send")
async def send_mail(to: str, subject: str, *, cc: int = 0) -> dict[str, Any]:
    """Send one mail."""
    sent.append(to)
    return {"sent": to, "cc": cc}


@register("mail", "count")
async def count_mail() -> int:
    return len(sent)


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    sent.clear()


def completion(message: dict[str, Any], finish_reason: str) -> dict[str, Any]:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-test",
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": message}],
    }


def tool_call_then_text(name: str, arguments: dict[str, Any], text: str) -> Upstream:
    function = {"name": name, "arguments": json.dumps(arguments)}
    call = {"id": "call_1", "type": "function", "function": function}
    replies = iter(
        [
            completion({"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"),
            completion({"role": "assistant", "content": text}, "stop"),
        ]
    )
    return Upstream(lambda request: httpx2.Response(200, json=next(replies)))


def seam(upstream: Upstream) -> MediatedHttp:
    return MediatedHttp("openai", origins=[API], transport=upstream.transport(), kind="model")


def targets(log: EventLog, event_type: AuditEventType) -> list[str | None]:
    return [event.target for event in log.of(event_type)]


async def test_pydantic_tools_describe_each_parameter_and_run_through_mediation() -> None:
    log = EventLog()
    async with running(registered=[send_mail, count_mail], log=log) as ctx:
        send, count = pydantic_tools(ctx, [send_mail, count_mail])
        assert (send.name, send.description) == ("send_mail", "Send one mail.")
        assert (count.name, count.description) == ("count_mail", "count_mail")
        assert send.function_schema.json_schema == {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "cc": {"type": "integer"},
            },
            "required": ["to", "subject"],
            "additionalProperties": False,
        }
        agent = Agent(TestModel(call_tools=["send_mail"]), tools=[send, count])
        result = await agent.run("mail someone")
    assert len(sent) == 1
    assert json.loads(json.loads(result.output)["send_mail"]) == {"sent": sent[0], "cc": 0}
    assert targets(log, AuditEventType.OPERATION_COMPLETED) == ["tool_call:mail.send"]


async def test_pydantic_tools_can_be_named_by_route() -> None:
    async with running(registered=[send_mail]) as ctx:
        [tool] = pydantic_tools(ctx, [send_mail], names="route")
    assert tool.name == "mail_send"


async def test_an_agent_run_sends_model_calls_and_tool_calls_through_mediation() -> None:
    log = EventLog()
    upstream = tool_call_then_text("send_mail", CALL, "sent it")
    async with running(seam(upstream), registered=[send_mail], log=log) as ctx:
        model = OpenAIChatModel("gpt-test", provider=openai_provider(ctx, api_key="test-key"))
        agent = Agent(model, tools=pydantic_tools(ctx, [send_mail]))
        result = await agent.run("mail a")
    assert result.output == "sent it"
    assert sent == ["a@example.com"]
    assert [request.url.path for request in upstream.requests] == ["/v1/chat/completions"] * 2
    first, second = (json.loads(request.content) for request in upstream.requests)
    assert first["tools"][0]["function"]["name"] == "send_mail"
    answer = second["messages"][-1]
    assert (answer["role"], answer["tool_call_id"]) == ("tool", "call_1")
    assert json.loads(answer["content"]) == {"sent": "a@example.com", "cc": 0}
    assert targets(log, AuditEventType.OPERATION_COMPLETED) == [
        "model_call:openai.http",
        "tool_call:mail.send",
        "model_call:openai.http",
    ]


async def test_a_tool_the_policy_does_not_allow_is_refused_and_the_run_fails() -> None:
    log = EventLog()
    upstream = tool_call_then_text("send_mail", CALL, "sent it")
    async with running(seam(upstream), registered=[count_mail], log=log) as ctx:
        model = OpenAIChatModel("gpt-test", provider=openai_provider(ctx, api_key="test-key"))
        agent = Agent(model, tools=pydantic_tools(ctx, [send_mail]))
        with pytest.raises(MediationDenied, match="^unregistered_operation") as raised:
            await agent.run("mail a")
    assert raised.value.reason == "unregistered_operation"
    assert sent == []
    assert len(upstream.requests) == 1
    assert targets(log, AuditEventType.OPERATION_DENIED) == ["tool_call:mail.send"]


async def test_openai_provider_needs_a_registered_provider() -> None:
    async with running(seam(Upstream())) as ctx:
        with pytest.raises(SdkError, match=r"'azure' is not registered; available: \['openai'\]"):
            openai_provider(ctx, provider="azure", api_key="k")
