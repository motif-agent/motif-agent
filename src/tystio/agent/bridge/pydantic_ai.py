from collections.abc import Sequence
from typing import Any

from tystio.agent.bridge.http import client
from tystio.agent.bridge.tools import MediatedContext, MediatedTool, ToolNames, described_tools
from tystio.agent.sdk.errors import install_hint

MODULE = "bridge/pydantic_ai.py"
PROVIDER = "openai"
INSTALL_HINT = install_hint("pydantic-ai")

try:
    from pydantic_ai import Tool
    from pydantic_ai.providers.openai import OpenAIProvider
except ImportError as error:
    raise ImportError(
        f"{MODULE}: {error.name}: package is not installed; {INSTALL_HINT}"
    ) from error


def pydantic_tools(
    ctx: MediatedContext, tools: Sequence[MediatedTool], *, names: ToolNames = "function"
) -> list[Tool[Any]]:
    """pydantic-ai tools whose every call goes through ``ctx.call``; a refusal fails the run."""
    return [
        Tool.from_schema(tool.run, tool.name, tool.description, tool.schema)
        for tool in described_tools(ctx, tools, names=names)
    ]


def openai_provider(
    ctx: MediatedContext, *, provider: str = PROVIDER, **options: Any
) -> OpenAIProvider:
    """A pydantic-ai ``OpenAIProvider`` whose requests go through the provider's mediated client."""
    return OpenAIProvider(http_client=client(ctx, provider), **options)


__all__ = ["PROVIDER", "openai_provider", "pydantic_tools"]
