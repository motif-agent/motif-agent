import json
import threading
import weakref
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.core.effects import (
    DefinitelyNotExecuted,
    EffectIds,
    EffectState,
    MediatedContext,
    ToolOutcomeUnconfirmed,
)
from motif.agent.core.kernel import MODEL_ACTION, Adapter, Operation, OperationKind, json_bytes

INSTALL_HINT = "install the optional dependency with: pip install 'motif-agent[langchain]'"

try:
    from langchain_core.callbacks import (
        AsyncCallbackManagerForLLMRun,
        CallbackManagerForLLMRun,
    )
    from langchain_core.language_models import BaseChatModel, LanguageModelInput
    from langchain_core.messages import (
        AIMessage,
        BaseMessage,
        convert_to_messages,
        convert_to_openai_messages,
    )
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_core.runnables import Runnable
    from langchain_core.tools import BaseTool, StructuredTool
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from pydantic import BaseModel, PrivateAttr, ValidationError
except ImportError as error:
    raise ImportError(
        f"ext/langchain.py: langchain_core: package is not installed; {INSTALL_HINT}"
    ) from error


def chat_model_adapter(model: BaseChatModel) -> Adapter:
    async def complete(content: bytes, operation: Operation) -> bytes:
        payload = json.loads(content)
        messages = convert_to_messages(payload["messages"])
        tools = payload.get("tools") or []
        runnable: Runnable[LanguageModelInput, BaseMessage] = (
            model.bind_tools(tools, tool_choice=payload.get("tool_choice")) if tools else model
        )
        reply = await runnable.ainvoke(messages, stop=payload.get("stop"))
        return json_bytes(convert_to_openai_messages(reply))

    return complete


class MediatedChatModel(BaseChatModel):
    resource: str
    tool_schemas: tuple[dict[str, Any], ...] = ()
    tool_choice: str | None = None
    _context: MediatedContext = PrivateAttr()

    def __init__(self, context: MediatedContext, resource: str, **data: Any) -> None:
        super().__init__(**{**data, "resource": resource})
        self._context = context

    @property
    def _llm_type(self) -> str:
        return "agent-mediated"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError(
            "ext/langchain.py: MediatedChatModel: only the async interface is mediated; use ainvoke"
        )

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if kwargs:
            raise TypeError(
                f"ext/langchain.py: MediatedChatModel: unsupported options {sorted(kwargs)}"
            )
        payload: dict[str, Any] = {"messages": convert_to_openai_messages(messages)}
        if self.tool_schemas:
            payload["tools"] = list(self.tool_schemas)
        if self.tool_choice is not None:
            payload["tool_choice"] = self.tool_choice
        if stop:
            payload["stop"] = list(stop)
        reply = await self._context.invoke(
            OperationKind.MODEL_CALL, self.resource, MODEL_ACTION, payload
        )
        message = convert_to_messages([reply])[0]
        if not isinstance(message, AIMessage):
            raise ValueError(
                "ext/langchain.py: MediatedChatModel: reply must be an assistant message"
            )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        if kwargs:
            raise TypeError(f"ext/langchain.py: bind_tools: unsupported options {sorted(kwargs)}")
        schemas = tuple(convert_to_openai_tool(tool) for tool in tools)
        return self.model_copy(update={"tool_schemas": schemas, "tool_choice": tool_choice})


def tool_adapter(tool: BaseTool) -> Adapter:
    async def run(content: bytes, operation: Operation) -> bytes:
        arguments = _bound_arguments(tool, content)
        return json_bytes(await tool.ainvoke(arguments))

    return run


def _bound_arguments(tool: BaseTool, content: bytes) -> dict[str, Any]:
    try:
        arguments = json.loads(content)
        if not isinstance(arguments, dict):
            raise ValueError("ext/langchain.py: tool: payload must be a JSON object")
        schema = tool.args_schema
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            unknown = set(arguments) - set(schema.model_fields)
            if unknown:
                raise ValueError(f"ext/langchain.py: tool: unknown arguments {sorted(unknown)}")
            schema.model_validate(arguments)
    except (ValueError, ValidationError) as error:
        raise DefinitelyNotExecuted(
            f"ext/langchain.py: tool: payload does not match {tool.name}"
        ) from error
    return arguments


_EFFECT_IDS: "weakref.WeakKeyDictionary[Any, dict[str, EffectIds]]" = weakref.WeakKeyDictionary()
_EFFECT_IDS_LOCK = threading.Lock()


def _effect_ids_of(context: MediatedContext, label: str) -> EffectIds:
    with _EFFECT_IDS_LOCK:
        try:
            per_context = _EFFECT_IDS.setdefault(context, {})
        except TypeError:
            raise TypeError(
                "ext/langchain.py: mediated_tool: context must support weak references"
            ) from None
        effect_ids = per_context.get(label)
        if effect_ids is None:
            effect_ids = per_context[label] = EffectIds(context.run_id, label)
        return effect_ids


def mediated_tool(
    context: MediatedContext, tool: BaseTool, resource: str, action: str
) -> StructuredTool:
    effect_ids = _effect_ids_of(context, tool.name)

    async def call(**arguments: Any) -> Any:
        effect_id = next(effect_ids)
        outcome = await context.call(resource, action, arguments, effect_id=effect_id)
        if outcome.state is not EffectState.CONFIRMED or outcome.result is None:
            raise ToolOutcomeUnconfirmed(effect_id, outcome.state, module="ext/langchain.py")
        return json.loads(outcome.result)

    return StructuredTool.from_function(
        coroutine=call,
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
    )


@dataclass(frozen=True)
class LangChainModel:
    resource: str
    model: BaseChatModel

    @property
    def route(self) -> tuple[OperationKind, str, str]:
        return (OperationKind.MODEL_CALL, self.resource, MODEL_ACTION)

    @property
    def adapter(self) -> Adapter:
        return chat_model_adapter(self.model)


@dataclass(frozen=True)
class LangChainTool:
    tool: BaseTool
    resource: str
    action: str

    @property
    def route(self) -> tuple[OperationKind, str, str]:
        return (OperationKind.TOOL_CALL, self.resource, self.action)

    @property
    def adapter(self) -> Adapter:
        return tool_adapter(self.tool)

    def mediated(self, context: MediatedContext) -> StructuredTool:
        return mediated_tool(context, self.tool, self.resource, self.action)
