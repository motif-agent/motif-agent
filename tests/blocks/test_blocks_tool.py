from typing import Any

import pytest

from block_fakes import running
from motif.agent.blocks import tool
from motif.agent.blocks.calculate import calculate
from motif.agent.blocks.tool import (
    MAX_DISPATCH_DEPTH,
    ToolDispatchInvalid,
)
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import Context, agent, block, register

forecasts: list[tuple[str, str]] = []


@register("weather", "read")
async def weather(city: str, unit: str = "c") -> dict[str, Any]:
    forecasts.append((city, unit))
    return {"city": city, "temperature": 21, "unit": unit}


@register("clock", "read")
async def clock() -> str:
    return "noon"


@block
async def shout(ctx: Context, text: str) -> str:
    return text.upper()


@agent
async def doubler(ctx: Context, number: int) -> int:
    return number * 2


depths: list[int] = []


@block
async def nested(ctx: Context, level: int) -> int:
    depths.append(level)
    return int(
        await tool.dispatch(ctx, {"nested": nested}, "nested", arguments={"level": level + 1})
    )


async def not_decorated(ctx: Context, value: int) -> int:
    return value


TOOLS: dict[str, Any] = {
    "weather": weather,
    "shout": shout,
    "calculate": calculate,
    "doubler": doubler,
}


async def test_tool_dispatch_runs_a_registered_tool_through_the_journal() -> None:
    forecasts.clear()
    async with running(registered=[weather], agents=[doubler]) as ctx:
        answer = await tool.dispatch(
            ctx, TOOLS, "weather", effect_id="effect-1", arguments={"city": "Seoul"}
        )
        explicit = await tool.dispatch(
            ctx, TOOLS, "weather", effect_id="effect-2", arguments={"city": "Busan", "unit": "f"}
        )
    assert answer == {"city": "Seoul", "temperature": 21, "unit": "c"}
    assert explicit["unit"] == "f"
    assert forecasts == [("Seoul", "c"), ("Busan", "f")]


async def test_tool_dispatch_without_an_effect_id_uses_the_declared_key() -> None:
    forecasts.clear()
    async with running(registered=[weather], agents=[doubler]) as ctx:
        answer = await tool.dispatch(ctx, TOOLS, "weather", arguments={"city": "Jeju"})
    assert answer["city"] == "Jeju"
    assert forecasts == [("Jeju", "c")]


async def test_tool_dispatch_runs_blocks_and_agents_with_the_context() -> None:
    async with running(registered=[weather], agents=[doubler]) as ctx:
        assert await tool.dispatch(ctx, TOOLS, "shout", arguments={"text": "hi"}) == "HI"
        assert await tool.dispatch(ctx, TOOLS, "calculate", arguments={"expression": "6 * 7"}) == 42
        assert await tool.dispatch(ctx, TOOLS, "doubler", arguments={"number": 4}) == 8


async def test_a_registered_tool_missing_from_the_runtime_is_refused_by_the_kernel() -> None:
    forecasts.clear()
    async with running(registered=[clock]) as ctx:
        assert (
            await tool.dispatch(ctx, {"clock": clock}, "clock", effect_id="effect-0", arguments={})
            == "noon"
        )
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await tool.dispatch(
                ctx, TOOLS, "weather", effect_id="effect-1", arguments={"city": "Seoul"}
            )
    assert forecasts == []


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("unknown", {}, "name: 'unknown' is not an offered tool"),
        ("Weather", {"city": "x"}, "name: 'Weather' is not an offered tool"),
        ("weather", {}, "arguments: do not fit tool 'weather'.*city"),
        ("weather", {"city": "x", "wind": 1}, "arguments: do not fit tool 'weather'"),
        ("shout", {}, "arguments: do not fit tool 'shout'.*text"),
        ("shout", {"text": "x", "ctx": None}, "arguments: do not fit tool 'shout'"),
        ("doubler", {"count": 1}, "arguments: do not fit tool 'doubler'"),
    ],
)
async def test_tool_dispatch_refuses_unknown_names_and_unfitting_arguments(
    name: str, arguments: dict[str, Any], message: str
) -> None:
    forecasts.clear()
    async with running(registered=[weather], agents=[doubler]) as ctx:
        with pytest.raises(ToolDispatchInvalid, match=message):
            await tool.dispatch(ctx, TOOLS, name, effect_id="effect", arguments=arguments)
    assert forecasts == []


async def test_tool_dispatch_refuses_undecorated_callables_and_misplaced_effect_ids() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="every value must be a registered tool"):
            await tool.dispatch(
                ctx, {"plain": not_decorated}, "plain", effect_id="e", arguments={"value": 1}
            )
        with pytest.raises(ValueError, match="every value must be a registered tool"):
            await tool.dispatch(
                ctx,
                {**TOOLS, "plain": not_decorated},
                "shout",
                arguments={"text": "x"},
            )
        with pytest.raises(ValueError, match="effect_id: must be a non-empty string when given"):
            await tool.dispatch(ctx, TOOLS, "weather", effect_id="", arguments={"city": "Seoul"})
        for name, arguments in (("shout", {"text": "x"}), ("doubler", {"number": 1})):
            with pytest.raises(ValueError, match="effect_id: is only used with a registered tool"):
                await tool.dispatch(ctx, TOOLS, name, effect_id="e", arguments=arguments)


async def test_nested_dispatch_stops_at_the_depth_limit() -> None:
    depths.clear()
    async with running() as ctx:
        with pytest.raises(ToolDispatchInvalid, match=f"limited to {MAX_DISPATCH_DEPTH} levels"):
            await nested(ctx, 0)
        assert depths == list(range(MAX_DISPATCH_DEPTH + 1))
        depths.clear()
        assert await tool.dispatch(ctx, TOOLS, "shout", arguments={"text": "again"}) == "AGAIN"
