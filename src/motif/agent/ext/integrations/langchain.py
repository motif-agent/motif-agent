from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.core.checks import require_nonempty_text
from motif.agent.core.digest import canonical_bytes, exact_json, strict_json
from motif.agent.core.effects.errors import DefinitelyNotExecuted
from motif.agent.core.effects.outcome import MediatedContext
from motif.agent.core.effects.state import EffectState
from motif.agent.core.mediation.kernel import (
    MODEL_ACTION,
    Adapter,
    Operation,
    OperationKind,
)
from motif.agent.sdk.errors import ToolOutcomeUnconfirmed, install_hint

MODULE = "ext/integrations/langchain.py"

INSTALL_HINT = install_hint("langchain")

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
        f"{MODULE}: langchain_core: package is not installed; {INSTALL_HINT}"
    ) from error


def chat_model_adapter(model: BaseChatModel) -> Adapter:
    async def complete(content: bytes, operation: Operation) -> bytes:
        payload = strict_json(content)
        messages = convert_to_messages(payload["messages"])
        tools = payload.get("tools") or []
        runnable: Runnable[LanguageModelInput, BaseMessage] = (
            model.bind_tools(tools, tool_choice=payload.get("tool_choice")) if tools else model
        )
        reply = await runnable.ainvoke(messages, stop=payload.get("stop"))
        return canonical_bytes(convert_to_openai_messages(reply))

    return complete


class MediatedChatModel(BaseChatModel):
    resource: str
    tool_schemas: tuple[dict[str, Any], ...] = ()
    tool_choice: str | None = None
    _context: MediatedContext = PrivateAttr()

    def __init__(self, context: MediatedContext, resource: str, **data: Any) -> None:
        require_nonempty_text(MODULE, "resource", resource)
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
            f"{MODULE}: MediatedChatModel: only the async interface is mediated; use ainvoke"
        )

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if kwargs:
            raise TypeError(f"{MODULE}: MediatedChatModel: unsupported options {sorted(kwargs)}")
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
            raise ValueError(f"{MODULE}: MediatedChatModel: reply must be an assistant message")
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        if kwargs:
            raise TypeError(f"{MODULE}: bind_tools: unsupported options {sorted(kwargs)}")
        schemas = tuple(convert_to_openai_tool(tool) for tool in tools)
        return self.model_copy(update={"tool_schemas": schemas, "tool_choice": tool_choice})


def tool_adapter(tool: BaseTool) -> Adapter:
    async def run(content: bytes, operation: Operation) -> bytes:
        arguments = _bound_arguments(tool, content)
        return canonical_bytes(await tool.ainvoke(arguments))

    return run


def _bound_arguments(tool: BaseTool, content: bytes) -> dict[str, Any]:
    try:
        arguments = strict_json(content)
        if not isinstance(arguments, dict):
            raise ValueError(f"{MODULE}: tool: payload must be a JSON object")
        schema = tool.args_schema
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            unknown = set(arguments) - set(schema.model_fields)
            if unknown:
                raise ValueError(f"{MODULE}: tool: unknown arguments {sorted(unknown)}")
            schema.model_validate(arguments)
    except (ValueError, ValidationError) as error:
        raise DefinitelyNotExecuted(
            f"{MODULE}: tool: payload does not match {tool.name}"
        ) from error
    return arguments


def mediated_tool(
    context: MediatedContext, tool: BaseTool, resource: str, action: str
) -> StructuredTool:
    effect_ids = context.effect_ids(tool.name)

    async def call(**arguments: Any) -> Any:
        effect_id = next(effect_ids)
        outcome = await context.call(resource, action, arguments, effect_id=effect_id)
        if outcome.state is not EffectState.CONFIRMED or outcome.result is None:
            raise ToolOutcomeUnconfirmed(effect_id, outcome.state, module=MODULE)
        return exact_json(outcome.result)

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

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "resource", self.resource)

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

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "resource", self.resource)
        require_nonempty_text(MODULE, "action", self.action)

    @property
    def route(self) -> tuple[OperationKind, str, str]:
        return (OperationKind.TOOL_CALL, self.resource, self.action)

    @property
    def adapter(self) -> Adapter:
        return tool_adapter(self.tool)

    def mediated(self, context: MediatedContext) -> StructuredTool:
        return mediated_tool(context, self.tool, self.resource, self.action)


__all__ = [
    "LangChainModel",
    "LangChainTool",
    "MediatedChatModel",
    "chat_model_adapter",
    "mediated_tool",
    "tool_adapter",
]
