import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from tystio.agent.app import App
from tystio.agent.ext.integrations.mcp import mcp_toolset
from tystio.agent.sdk import Context

NUMBERS = {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}}


@dataclass
class Listed:
    name: str
    description: str
    input_schema: dict


@dataclass
class Page:
    tools: list[Listed]
    next_cursor: str | None = None


@dataclass
class Result:
    content: list[dict] = field(default_factory=list)


class CalculatorServer:
    async def list_tools(self, *, cursor: str | None = None, cache_mode: str = "use") -> Page:
        return Page([Listed("add", "Add two integers", NUMBERS), Listed("reset", "Reset", {})])

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Result:
        total = sum((arguments or {}).values())
        return Result([{"type": "text", "text": str(total)}])


def small_numbers(arguments: dict) -> None:
    if any(abs(value) > 1000 for value in arguments.values()):
        raise ValueError("numbers above 1000 are not allowed")


async def main() -> None:
    toolset = await mcp_toolset(CalculatorServer(), "calc", {"add": small_numbers})
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    for tool in toolset.tools:
        app.tool(name=f"{tool.resource}.{tool.action}", key_scope="call")(tool.call)

    @app.agent()
    async def add(ctx: Context, a: object, b: object) -> str:
        outcome = await ctx.call("calc", "add", {"a": a, "b": b})
        if outcome.result is None:
            return f"{outcome.state}: not sent"
        reply = json.loads(outcome.result)
        return f"{outcome.state}: {reply['content'][0]['text']}"

    try:
        print("tools", [tool.action for tool in toolset.tools])
        for a, b in ((2, 3), (2, "three"), (2, 5000)):
            print(a, b, await app.arun("add", a=a, b=b))
    finally:
        await app.aclose()


asyncio.run(main())
