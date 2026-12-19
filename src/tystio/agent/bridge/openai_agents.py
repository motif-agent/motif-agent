from collections.abc import Awaitable, Callable, Mapping, Sequence
from types import MappingProxyType
from typing import Any, Literal

from tystio.agent.bridge.http import client
from tystio.agent.bridge.tools import MediatedContext, MediatedTool, ToolNames, described_tools
from tystio.agent.kernel.digest import strict_json
from tystio.agent.sdk.errors import install_hint

MODULE = "bridge/openai_agents.py"
PROVIDER = "openai"
INSTALL_HINT = install_hint("openai-agents")

try:
    from agents import (
        FunctionTool,
        Model,
        OpenAIChatCompletionsModel,
        OpenAIResponsesModel,
        RunConfig,
        Tool,
    )
    from openai import AsyncOpenAI
except ImportError as error:
    raise ImportError(
        f"{MODULE}: {error.name}: package is not installed; {INSTALL_HINT}"
    ) from error

type AgentsApi = Literal["responses", "chat_completions"]

MODELS: Mapping[str, type[OpenAIResponsesModel] | type[OpenAIChatCompletionsModel]] = (
    MappingProxyType(
        {"responses": OpenAIResponsesModel, "chat_completions": OpenAIChatCompletionsModel}
    )
)


def _invoker(run: Callable[..., Awaitable[str]], name: str) -> Callable[[Any, str], Awaitable[str]]:
    async def invoke(tool_context: Any, arguments: str) -> str:
        value = strict_json(arguments or "{}")
        if not isinstance(value, dict):
            raise ValueError(f"{MODULE}: tools: '{name}' arguments must be a JSON object")
        return await run(**value)

    return invoke


def function_tools(
    ctx: MediatedContext, tools: Sequence[MediatedTool], *, names: ToolNames = "function"
) -> list[Tool]:
    """Agents SDK tools whose every call goes through ``ctx.call``; a refusal fails the run."""
    return [
        FunctionTool(
            name=tool.name,
            description=tool.description,
            params_json_schema=tool.schema,
            on_invoke_tool=_invoker(tool.run, tool.name),
            strict_json_schema=False,
        )
        for tool in described_tools(ctx, tools, names=names)
    ]


def agents_model(
    ctx: MediatedContext,
    model: str,
    *,
    provider: str = PROVIDER,
    api: AgentsApi = "responses",
    **options: Any,
) -> Model:
    """An Agents SDK model whose OpenAI requests go through the provider's mediated client."""
    kind = MODELS.get(api)
    if kind is None:
        raise ValueError(f"{MODULE}: api: {api!r} must be 'responses' or 'chat_completions'")
    openai = AsyncOpenAI(http_client=client(ctx, provider), **options)
    return kind(model=model, openai_client=openai)


def run_config(
    ctx: MediatedContext,
    model: str,
    *,
    provider: str = PROVIDER,
    api: AgentsApi = "responses",
    **options: Any,
) -> RunConfig:
    """Every agent on the mediated model; tracing is off, as its exporter is not mediated."""
    mediated = agents_model(ctx, model, provider=provider, api=api, **options)
    return RunConfig(model=mediated, tracing_disabled=True)


__all__ = ["PROVIDER", "AgentsApi", "agents_model", "function_tools", "run_config"]
