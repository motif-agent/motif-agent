import json
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel

from block_fakes import running
from tystio.agent.ext.integrations.langchain import (
    LangChainModel,
    LangChainTool,
    MediatedChatModel,
    chat_model_adapter,
    tool_adapter,
)
from tystio.agent.kernel.digest import UnverifiableValue
from tystio.agent.kernel.effects.errors import DefinitelyNotExecuted
from tystio.agent.kernel.effects.ids import EffectIds
from tystio.agent.kernel.effects.outcome import EffectOutcome
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.kernel.operation import MODEL_ACTION, Operation, OperationKind
from tystio.agent.kernel.principal import PrincipalContext, PrincipalRef
from tystio.agent.recipes.tool_execution import run_tool
from tystio.agent.sdk import Context as SdkContext
from tystio.agent.sdk import block
from tystio.agent.sdk.errors import ToolOutcomeUnconfirmed

ME = PrincipalRef("user", "u")
OPERATION = Operation(
    kind=OperationKind.MODEL_CALL,
    principal=PrincipalContext(ME, ME, ME, "t"),
    resource="llm",
    action=MODEL_ACTION,
    payload_digest="0" * 64,
)


@tool(description="Add two numbers.")
def add(a: int, b: int) -> int:
    return a + b


class Context:
    run_id = "run-9"

    def __init__(self, reply: Any = None, outcome: EffectOutcome | None = None) -> None:
        self.reply = reply
        self.outcome = outcome
        self.invocations: list[tuple[OperationKind, str, str, Any]] = []
        self.calls: list[tuple[str, str, Any, str]] = []
        self.sequences: dict[str, EffectIds] = {}

    def effect_ids(self, label: str) -> EffectIds:
        return self.sequences.setdefault(label, EffectIds(self.run_id, label))

    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any:
        self.invocations.append((kind, resource, action, value))
        return self.reply

    async def call(self, resource: str, action: str, value: Any, *, effect_id: str) -> Any:
        self.calls.append((resource, action, value, effect_id))
        return self.outcome


class RecordingModel(FakeMessagesListChatModel):
    bound: list[tuple[list[Any], str | None]] = []

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        self.bound.append((list(tools), tool_choice))
        return self


async def test_chat_model_adapter_converts_messages_and_binds_tools() -> None:
    reply = AIMessage(content="", tool_calls=[{"name": "add", "args": {"a": 1}, "id": "c1"}])
    model = RecordingModel(responses=[AIMessage(content="plain"), reply])
    model.bound.clear()
    adapter = LangChainModel("llm", model).adapter
    plain = json.loads(
        await adapter(
            json.dumps({"messages": [{"role": "user", "content": "hi"}]}).encode(), OPERATION
        )
    )
    assert plain == {"role": "assistant", "content": "plain"}
    assert model.bound == []
    schema = {"type": "function", "function": {"name": "add", "parameters": {}}}
    payload = {
        "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "go"}],
        "tools": [schema],
        "tool_choice": "auto",
        "stop": ["END"],
    }
    with_tools = json.loads(
        await chat_model_adapter(model)(json.dumps(payload).encode(), OPERATION)
    )
    assert with_tools["tool_calls"][0]["function"]["name"] == "add"
    assert json.loads(with_tools["tool_calls"][0]["function"]["arguments"]) == {"a": 1}
    assert model.bound == [([schema], "auto")]
    assert LangChainModel("llm", model).route == (OperationKind.MODEL_CALL, "llm", "complete")


async def test_mediated_chat_model_routes_through_the_context() -> None:
    context = Context(reply={"role": "assistant", "content": "done"})
    model = MediatedChatModel(context, "llm")
    assert model._llm_type == "agent-mediated"
    result = await model.ainvoke([SystemMessage("s"), HumanMessage("hello")], stop=["X"])
    assert result.content == "done"
    kind, resource, action, payload = context.invocations[0]
    assert (kind, resource, action) == (OperationKind.MODEL_CALL, "llm", "complete")
    assert payload == {
        "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "hello"}],
        "stop": ["X"],
    }


async def test_mediated_chat_model_bind_tools_includes_schemas_and_choice() -> None:
    context = Context(reply={"role": "assistant", "content": "ok"})
    bound = MediatedChatModel(context, "llm").bind_tools([add], tool_choice="add")
    await bound.ainvoke("hi")
    payload = context.invocations[0][3]
    assert payload["tool_choice"] == "add"
    assert [t["function"]["name"] for t in payload["tools"]] == ["add"]
    assert "stop" not in payload
    with pytest.raises(TypeError, match=r"bind_tools: unsupported options \['strict'\]"):
        MediatedChatModel(context, "llm").bind_tools([add], strict=True)


async def test_mediated_chat_model_refusals() -> None:
    model = MediatedChatModel(Context(reply={"role": "user", "content": "x"}), "llm")
    with pytest.raises(ValueError, match="reply must be an assistant message"):
        await model.ainvoke("hi")
    with pytest.raises(NotImplementedError, match="only the async interface is mediated"):
        model.invoke("hi")
    with pytest.raises(TypeError, match=r"unsupported options \['temperature'\]"):
        await model._agenerate([HumanMessage("x")], temperature=0.1)


async def test_tool_adapter_validates_payload_before_running() -> None:
    route = LangChainTool(add, "calc", "add")
    assert route.route == (OperationKind.TOOL_CALL, "calc", "add")
    adapter = route.adapter
    assert await adapter(b'{"a": 2, "b": 3}', OPERATION) == b"5"
    for bad in (b"[1, 2]", b"not json", b'{"a": 1, "b": 2, "c": 3}', b'{"a": "x", "b": 2}'):
        with pytest.raises(DefinitelyNotExecuted, match="payload does not match add"):
            await adapter(bad, OPERATION)


async def test_tool_adapter_with_a_dict_schema_skips_model_validation() -> None:
    class Loose(BaseTool):
        name: str = "loose"
        description: str = "takes anything"
        args_schema: Any = {"type": "object", "properties": {"x": {"type": "string"}}}

        def _run(self, **kwargs: Any) -> Any:
            return kwargs

        async def _arun(self, **kwargs: Any) -> Any:
            return {"got": kwargs}

    assert json.loads(await tool_adapter(Loose())(b'{"x": "y"}', OPERATION)) == {"got": {"x": "y"}}


async def test_mediated_tool_returns_confirmed_results_and_refuses_others() -> None:
    confirmed = Context(outcome=EffectOutcome("x", EffectState.CONFIRMED, b'{"sum": 3}'))
    wrapped = LangChainTool(add, "calc", "add").mediated(confirmed)
    assert wrapped.name == "add" and wrapped.description == add.description
    assert await wrapped.ainvoke({"a": 1, "b": 2}) == {"sum": 3}
    assert confirmed.calls == [("calc", "add", {"a": 1, "b": 2}, "c:=run-9:add:1")]
    for outcome in (
        EffectOutcome("x", EffectState.UNKNOWN, b"1"),
        EffectOutcome("x", EffectState.CONFIRMED, None),
    ):
        context = Context(outcome=outcome)
        with pytest.raises(
            ToolOutcomeUnconfirmed, match="effect 'c:=run-9:add:1' ended in state"
        ) as raised:
            await LangChainTool(add, "calc", "add").mediated(context).ainvoke({"a": 1, "b": 2})
        assert raised.value.state is outcome.state


def test_args_schema_of_tool_is_a_model() -> None:
    schema = add.args_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    assert set(schema.model_fields) == {"a", "b"}


@pytest.mark.parametrize(
    ("result", "problem"),
    [
        (b'{"sum": 0.1000000000000000055511151231257827}', "cannot be held exactly"),
        (b'{"sum": 1, "sum": 2}', "appears twice"),
    ],
)
async def test_a_mediated_tool_result_is_read_as_strictly_as_an_sdk_tool_result(
    result: bytes, problem: str
) -> None:
    context = Context(outcome=EffectOutcome("x", EffectState.CONFIRMED, result))
    with pytest.raises(UnverifiableValue, match=problem):
        await LangChainTool(add, "calc", "add").mediated(context).ainvoke({"a": 1, "b": 2})


@block
async def lost_langchain_add(ctx: SdkContext, a: int, b: int) -> Any:
    lost = Context(outcome=EffectOutcome("x", EffectState.UNKNOWN, None))
    return await LangChainTool(add, "calc", "add").mediated(lost).ainvoke({"a": a, "b": b})


async def test_the_tool_recipe_reports_a_lost_langchain_reply_as_unconfirmed() -> None:
    async with running() as ctx:
        run = await run_tool(ctx, {"add": lost_langchain_add}, "add", {"a": 1, "b": 2})
    assert run.outcome == "unconfirmed" and run.may_have_run and not run.completed
