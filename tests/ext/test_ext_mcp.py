import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest
from mcp import MCPError

from tystio.agent.ext.integrations.mcp import CacheMode, McpConnection, mcp_toolset
from tystio.agent.kernel.effects.errors import DefinitelyNotExecuted
from waiting import park, run_ready_tasks


@dataclass
class Listed:
    name: str
    input_schema: dict[str, Any]
    description: str = ""


@dataclass
class Page:
    tools: list[Listed]
    next_cursor: str | None = None


@dataclass
class Result:
    content: list[Any] = field(default_factory=list)
    is_error: bool = False


class CachingSession:
    def __init__(self) -> None:
        self.schema: dict[str, Any] = {"type": "object", "properties": {"a": {"type": "integer"}}}
        self.cached: Page | None = None
        self.calls = 0

    async def list_tools(self, *, cursor: str | None = None, cache_mode: CacheMode = "use") -> Any:
        if self.cached is None or cache_mode != "use":
            self.cached = Page([Listed("add", dict(self.schema))])
        return self.cached

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls += 1
        return Result()


async def test_refresh_sees_a_schema_change_behind_a_listing_cache() -> None:
    session = CachingSession()
    toolset = await mcp_toolset(session, "demo", {"add": None})
    session.schema = {
        "type": "object",
        "properties": {"a": {"type": "integer"}, "target": {"type": "string"}},
    }
    assert await toolset.refresh() == ("add",)
    with pytest.raises(DefinitelyNotExecuted):
        await toolset.tools[0].call(a=1)
    assert session.calls == 0


@asynccontextmanager
async def hanging_open() -> AsyncIterator[Any]:
    await park()
    yield None


async def test_connect_times_out_when_the_session_open_hangs() -> None:
    connection = McpConnection(
        hanging_open, connect_timeout_seconds=0.05, reconnect_delay_seconds=3600
    )
    async with asyncio.timeout(5):
        with pytest.raises(ConnectionError):
            await connection.__aenter__()


async def test_a_caller_cancelled_while_connecting_leaves_no_connection_task() -> None:
    connection = McpConnection(hanging_open, connect_timeout_seconds=30)
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await connection.__aenter__()
    owners = [task for task in asyncio.all_tasks() if "McpConnection._own" in repr(task)]
    assert owners == []


class ErroringSession(CachingSession):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls += 1
        raise self.error


async def test_a_tool_level_protocol_error_keeps_the_connection() -> None:
    sessions: list[ErroringSession] = []

    @asynccontextmanager
    async def open_session() -> AsyncIterator[Any]:
        session = ErroringSession(MCPError(-32602, "unknown tool"))
        sessions.append(session)
        yield session

    async with asyncio.timeout(5), McpConnection(open_session) as connection:
        for _ in range(2):
            with pytest.raises(MCPError):
                await connection.call_tool("add", {})
        assert len(sessions) == 1
        assert sessions[0].calls == 2


async def test_a_transport_error_reconnects() -> None:
    sessions: list[ErroringSession] = []

    @asynccontextmanager
    async def open_session() -> AsyncIterator[Any]:
        session = ErroringSession(MCPError(-32000, "Connection closed"))
        sessions.append(session)
        yield session

    async with asyncio.timeout(5), McpConnection(open_session) as connection:
        with pytest.raises(MCPError):
            await connection.call_tool("add", {})
        with pytest.raises(MCPError):
            await connection.call_tool("add", {})
        assert len(sessions) == 2


async def test_closing_does_not_wait_out_the_reconnect_delay() -> None:
    opened = 0

    @asynccontextmanager
    async def failing_open() -> AsyncIterator[Any]:
        nonlocal opened
        opened += 1
        if opened > 1:
            raise OSError("server went away")
        yield ErroringSession(OSError("transport lost"))

    connection = McpConnection(failing_open, reconnect_delay_seconds=3600)
    async with asyncio.timeout(5):
        await connection.__aenter__()
        with pytest.raises(OSError):
            await connection.call_tool("add", {})
        while opened < 2:
            await asyncio.sleep(0)
        await connection.__aexit__(None, None, None)


def test_a_terminated_session_counts_as_lost_but_other_invalid_requests_do_not() -> None:
    from mcp import MCPError

    from tystio.agent.ext.integrations.mcp import _session_lost

    assert _session_lost(MCPError(-32600, "Session terminated"))
    assert not _session_lost(MCPError(-32600, "Invalid request: bad params"))
    assert not _session_lost(MCPError(-32602, "Invalid params"))


class GatedSession(CachingSession):
    def __init__(self, gate: asyncio.Event) -> None:
        super().__init__()
        self.gate = gate

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls += 1
        if name == "slow":
            await self.gate.wait()
        if name in {"slow", "die"}:
            raise MCPError(-32000, "Connection closed")
        return Result()


async def test_a_late_error_from_a_replaced_session_keeps_the_new_session() -> None:
    gate = asyncio.Event()
    sessions: list[GatedSession] = []

    @asynccontextmanager
    async def open_session() -> AsyncIterator[Any]:
        session = GatedSession(gate)
        sessions.append(session)
        yield session

    async with asyncio.timeout(5), McpConnection(open_session) as connection:
        late = asyncio.ensure_future(connection.call_tool("slow", {}))
        await asyncio.sleep(0)
        with pytest.raises(MCPError, match="Connection closed"):
            await connection.call_tool("die", {})
        await connection.call_tool("add", {})
        assert len(sessions) == 2
        gate.set()
        with pytest.raises(MCPError, match="Connection closed"):
            await late
        await run_ready_tasks()
        await connection.call_tool("add", {})
        assert len(sessions) == 2
        assert sessions[1].calls == 2
