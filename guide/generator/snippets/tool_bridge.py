import asyncio

from tystio.agent.app import App
from tystio.agent.bridge.tools import ExternalTools, described_tools
from tystio.agent.sdk import Context


def no_root_paths(arguments: dict) -> None:
    if str(arguments.get("path", "")).startswith("/"):
        raise ValueError("absolute paths are not allowed")


async def main() -> None:
    shell = ExternalTools("shell", {"read_file": no_root_paths})
    app = App.development(
        audit=None,
        banner=False,
        summary=False,
        trace=False,
        runtime_options={"adapters": {route.route: route.adapter for route in shell.providers}},
    )

    @app.tool(name="weather.lookup", key_scope="call")
    async def lookup(city: str) -> dict:
        return {"city": city, "forecast": "sunny"}

    @app.agent()
    async def plan(ctx: Context) -> list[str]:
        (weather,) = described_tools(ctx, [lookup])
        lines = [f"offered {weather.name} {weather.schema['required']}"]
        lines.append(f"ran {await weather.run(city='Seoul')}")
        await shell.authorize(ctx, "read_file", {"path": "notes.txt"})
        lines.append("authorized read_file notes.txt")
        try:
            await shell.authorize(ctx, "read_file", {"path": "/etc/passwd"})
        except ValueError as refused:
            lines.append(f"refused read_file: {refused}")
        return lines

    try:
        for line in await app.arun("plan"):
            print(line)
    finally:
        await app.aclose()


asyncio.run(main())
