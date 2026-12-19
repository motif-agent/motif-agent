import json
from typing import Any, cast

import httpx2
import pytest
from agents import (
    Agent,
    FunctionTool,
    OpenAIChatCompletionsModel,
    OpenAIResponsesModel,
    RunConfig,
    Runner,
)
from agents.exceptions import UserError

from block_fakes import EventLog, running
from bridge_fakes import Upstream
from tystio.agent.bridge.openai_agents import agents_model, function_tools, run_config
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


def function_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function_call",
        "id": "fc_1",
        "call_id": "call_1",
        "name": name,
        "arguments": json.dumps(arguments),
        "status": "completed",
    }


def text_message(text: str) -> dict[str, Any]:
    return {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }


def responses(*outputs: dict[str, Any]) -> Upstream:
    replies = iter(outputs)

    def answer(request: httpx2.Request) -> httpx2.Response:
        body = {
            "id": "resp_1",
            "object": "response",
            "created_at": 0,
            "model": "gpt-test",
            "status": "completed",
            "output": [next(replies)],
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
        }
        return httpx2.Response(200, json=body)

    return Upstream(answer)


def seam(upstream: Upstream) -> MediatedHttp:
    return MediatedHttp("openai", origins=[API], transport=upstream.transport(), kind="model")


def sent_bodies(upstream: Upstream) -> list[dict[str, Any]]:
    return [json.loads(request.content) for request in upstream.requests]


def invocable(ctx: Any, *tools: Any) -> list[FunctionTool]:
    made = function_tools(ctx, list(tools))
    assert all(isinstance(tool, FunctionTool) for tool in made)
    return [tool for tool in made if isinstance(tool, FunctionTool)]


def targets(log: EventLog, event_type: AuditEventType) -> list[str | None]:
    return [event.target for event in log.of(event_type)]


async def test_function_tools_describe_each_parameter_and_run_through_mediation() -> None:
    sent.clear()
    log = EventLog()
    async with running(registered=[send_mail, count_mail], log=log) as ctx:
        send, count = invocable(ctx, send_mail, count_mail)
        assert (send.name, send.description) == ("send_mail", "Send one mail.")
        assert (count.name, count.description) == ("count_mail", "count_mail")
        assert send.params_json_schema == {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "cc": {"type": "integer"},
            },
            "required": ["to", "subject"],
            "additionalProperties": False,
        }
        assert send.strict_json_schema is False
        answer = await send.on_invoke_tool(cast(Any, None), json.dumps(CALL))
        assert await count.on_invoke_tool(cast(Any, None), "") == "1"
    assert json.loads(answer) == {"sent": "a@example.com", "cc": 0}
    assert sent == ["a@example.com"]
    assert targets(log, AuditEventType.OPERATION_COMPLETED) == [
        "tool_call:mail.send",
        "tool_call:mail.count",
    ]


async def test_function_tools_can_be_named_by_route() -> None:
    async with running(registered=[send_mail]) as ctx:
        [tool] = function_tools(ctx, [send_mail], names="route")
    assert tool.name == "mail_send"


async def test_arguments_that_are_not_a_json_object_are_refused_before_the_call() -> None:
    sent.clear()
    async with running(registered=[send_mail]) as ctx:
        [send] = invocable(ctx, send_mail)
        with pytest.raises(
            ValueError,
            match=r"^bridge/openai_agents.py: tools: 'send_mail' arguments must be a JSON object",
        ):
            await send.on_invoke_tool(cast(Any, None), "[1]")
    assert sent == []


async def test_an_agent_run_sends_model_calls_and_tool_calls_through_mediation() -> None:
    sent.clear()
    log = EventLog()
    upstream = responses(function_call("send_mail", CALL), text_message("sent it"))
    async with running(seam(upstream), registered=[send_mail], log=log) as ctx:
        agent = Agent(
            name="mailer", instructions="Send mail.", tools=function_tools(ctx, [send_mail])
        )
        config = run_config(ctx, "gpt-test", api_key="test-key")
        result = await Runner.run(agent, "mail a", run_config=config)
    assert result.final_output == "sent it"
    assert sent == ["a@example.com"]
    assert [request.url.path for request in upstream.requests] == ["/v1/responses"] * 2
    first, second = sent_bodies(upstream)
    assert first["tools"][0]["name"] == "send_mail"
    output = second["input"][-1]
    assert (output["type"], output["call_id"]) == ("function_call_output", "call_1")
    assert json.loads(output["output"]) == {"sent": "a@example.com", "cc": 0}
    assert targets(log, AuditEventType.OPERATION_COMPLETED) == [
        "model_call:openai.http",
        "tool_call:mail.send",
        "model_call:openai.http",
    ]


async def test_a_tool_the_policy_does_not_allow_is_refused_and_the_run_fails() -> None:
    sent.clear()
    log = EventLog()
    upstream = responses(function_call("send_mail", CALL), text_message("sent it"))
    async with running(seam(upstream), registered=[count_mail], log=log) as ctx:
        agent = Agent(name="mailer", tools=function_tools(ctx, [send_mail]))
        with pytest.raises(UserError, match="Error running tool send_mail") as raised:
            await Runner.run(agent, "mail a", run_config=run_config(ctx, "gpt-test", api_key="k"))
    denied = raised.value.__cause__
    assert isinstance(denied, MediationDenied)
    assert denied.reason == "unregistered_operation"
    assert sent == []
    assert len(upstream.requests) == 1
    assert targets(log, AuditEventType.OPERATION_DENIED) == ["tool_call:mail.send"]


async def test_the_chat_completions_api_also_goes_through_the_provider() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        message = {"role": "assistant", "content": "hello"}
        choice = {"index": 0, "finish_reason": "stop", "message": message}
        body = {
            "id": "c1",
            "object": "chat.completion",
            "created": 0,
            "model": "gpt-test",
            "choices": [choice],
        }
        return httpx2.Response(200, json=body)

    upstream = Upstream(answer)
    async with running(seam(upstream)) as ctx:
        model = agents_model(ctx, "gpt-test", api="chat_completions", api_key="test-key")
        assert isinstance(model, OpenAIChatCompletionsModel)
        assert isinstance(agents_model(ctx, "gpt-test", api_key="k"), OpenAIResponsesModel)
        agent = Agent(name="greeter", model=model)
        result = await Runner.run(agent, "hi", run_config=RunConfig(tracing_disabled=True))
    assert result.final_output == "hello"
    assert [request.url.path for request in upstream.requests] == ["/v1/chat/completions"]


async def test_an_unknown_api_or_provider_is_refused() -> None:
    async with running(seam(Upstream())) as ctx:
        with pytest.raises(ValueError, match=r"^bridge/openai_agents.py: api: 'realtime' must be"):
            agents_model(ctx, "gpt-test", api=cast(Any, "realtime"), api_key="k")
        with pytest.raises(SdkError, match=r"'azure' is not registered; available: \['openai'\]"):
            agents_model(ctx, "gpt-test", provider="azure", api_key="k")
