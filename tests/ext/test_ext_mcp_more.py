import asyncio
import inspect
import logging
import urllib.request
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from mcp.types import TextContent

from motif.agent.core.effects.errors import DefinitelyNotExecuted
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.ext.integrations.mcp import (
    MAX_LIST_PAGES,
    CacheMode,
    McpConnection,
    McpToolFailed,
    McpToolset,
    follow_tool_changes,
    mcp_tools,
    mcp_toolset,
)

ADD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
    "required": ["a"],
}


@dataclass
class Listed:
    name: str
    input_schema: Any
    description: str | None = None


@dataclass
class Page:
    tools: list[Listed]
    next_cursor: str | None = None


@dataclass
class Result:
    content: list[Any] | None = field(default_factory=list)
    is_error: bool = False
    structured_content: Any = None


class FakeSession:
    def __init__(self, pages: list[list[Listed]] | None = None) -> None:
        self.pages = pages or [[Listed("add", ADD_SCHEMA, "Adds numbers"), Listed("other", {})]]
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self.result: Any = Result([TextContent(type="text", text="3")])
        self.cursors: list[str | None] = []
        self.list_error: Exception | None = None

    async def list_tools(self, *, cursor: str | None = None, cache_mode: CacheMode = "use") -> Any:
        assert cache_mode == "refresh"
        if self.list_error is not None:
            raise self.list_error
        self.cursors.append(cursor)
        index = 0 if cursor is None else int(cursor)
        following = str(index + 1) if index + 1 < len(self.pages) else None
        return Page(self.pages[index], following)

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((name, arguments))
        return self.result


def test_constructor_validates_names_and_limits() -> None:
    session = FakeSession()
    with pytest.raises(ValueError, match="resource: 'a.b' must match"):
        McpToolset(session, "a.b", {})
    with pytest.raises(ValueError, match="resource: '1x' must match"):
        McpToolset(session, "1x", {})
    with pytest.raises(ValueError, match="max_result_bytes: must be at least 1"):
        McpToolset(session, "demo", {}, max_result_bytes=0)
    with pytest.raises(ValueError, match="tool name 'bad name' is not a route name"):
        McpToolset(session, "demo", {"bad name": None})


async def test_load_exposes_allowed_tools_with_signatures_and_permissions() -> None:
    session = FakeSession([[Listed("add", ADD_SCHEMA, "Adds numbers")], [Listed("x-y.z", {})]])
    toolset = await mcp_toolset(session, "calc", {"add": None, "x-y.z": None})
    assert session.cursors == [None, "1"]
    add, other = toolset.tools
    assert (add.resource, add.action, add.description) == ("calc", "add", "Adds numbers")
    assert add.permission == Permission("calc", "add")
    assert add.input_schema == ADD_SCHEMA
    assert other.description == ""
    signature = inspect.signature(add.call)
    assert [(p.name, p.kind, p.default) for p in signature.parameters.values()] == [
        ("a", inspect.Parameter.KEYWORD_ONLY, inspect.Parameter.empty),
        ("b", inspect.Parameter.KEYWORD_ONLY, None),
    ]
    assert add.call.__name__ == "mcp_add"
    assert other.call.__name__ == "mcp_x_y_z"
    assert other.call.__qualname__ == "calc.x_y_z"
    assert add.call.__doc__ is None
    assert toolset.stale == frozenset()
    tools = await mcp_tools(session, "calc", {"add": None})
    assert [t.action for t in tools] == ["add"]


async def test_load_refuses_missing_tools_and_bad_schemas() -> None:
    with pytest.raises(ValueError, match=r"allow: \['nope'\] are not offered by demo"):
        await mcp_toolset(FakeSession(), "demo", {"nope": None, "add": None})
    cases = [
        ([], "input schema must be an object"),
        ({"type": "string"}, "input schema must be an object"),
        ({"type": "object", "properties": {"a": {"type": 5}}}, "is not valid JSON Schema"),
        ({"type": "object", "properties": {"not-id": {}}}, "'not-id' is not a Python identifier"),
        ({"type": "object", "properties": {"class": {}}}, "'class' is not a Python identifier"),
    ]
    for schema, message in cases:
        session = FakeSession([[Listed("t", schema)]])
        with pytest.raises(ValueError, match=message):
            await mcp_toolset(session, "demo", {"t": None})


class Marker:
    pass


async def test_a_schema_that_is_not_json_is_refused_and_refresh_reports_it_changed() -> None:
    for value in (Marker(), float("nan")):
        schema = {"type": "object", "properties": {"a": {"default": value}}}
        session = FakeSession([[Listed("t", schema)]])
        with pytest.raises(ValueError, match="t: input schema is not a JSON value"):
            await mcp_toolset(session, "demo", {"t": None})
    session = FakeSession([[Listed("t", {"type": "object", "properties": {"a": {}}})]])
    toolset = await mcp_toolset(session, "demo", {"t": None})
    session.pages = [[Listed("t", {"properties": {"a": {}}, "type": "object"})]]
    assert await toolset.refresh() == ()
    session.pages = [[Listed("t", {"type": "object", "properties": {"a": {"x": Marker()}}})]]
    assert await toolset.refresh() == ("t",)


async def test_listing_more_than_the_page_limit_is_refused() -> None:
    session = FakeSession([[Listed(f"t{i}", {})] for i in range(MAX_LIST_PAGES + 1)])
    with pytest.raises(ValueError, match=f"more than {MAX_LIST_PAGES} pages"):
        await mcp_toolset(session, "demo", {})


async def test_calls_validate_arguments_and_return_json_content() -> None:
    session = FakeSession()
    seen: list[Mapping[str, Any]] = []
    toolset = await mcp_toolset(session, "calc", {"add": seen.append})
    call = toolset.tools[0].call
    session.result = Result(
        [TextContent(type="text", text="3"), {"raw": 1}], structured_content={"sum": 3}
    )
    reply = await call(a=1, b=None)
    assert reply == {
        "content": [{"type": "text", "text": "3"}, {"raw": 1}],
        "structured": {"sum": 3},
    }
    assert session.calls == [("add", {"a": 1})]
    assert seen == [{"a": 1}]
    with pytest.raises(
        DefinitelyNotExecuted, match=r"calc.add: arguments break the input schema at \$.a \(type\)"
    ):
        await call(a="one")
    with pytest.raises(DefinitelyNotExecuted, match=r"at \$ \(required\)"):
        await call(b=2)
    assert len(session.calls) == 1


async def test_input_check_refusal_and_server_errors() -> None:
    session = FakeSession()

    def refuse(arguments: Mapping[str, Any]) -> None:
        if arguments["a"] > 10:
            raise PermissionError("too big")

    toolset = await mcp_toolset(session, "calc", {"add": refuse}, max_result_bytes=40)
    call = toolset.tools[0].call
    with pytest.raises(DefinitelyNotExecuted, match="input check refused the call") as refused:
        await call(a=11)
    assert isinstance(refused.value.__cause__, PermissionError)
    assert session.calls == []
    session.result = Result(is_error=True)
    with pytest.raises(McpToolFailed, match="calc.add: the server reported an error"):
        await call(a=1)
    session.result = Result([{"text": "x" * 100}])
    with pytest.raises(McpToolFailed, match="result of 31|exceeds 40"):
        await call(a=1)
    session.result = Result(None)
    assert await call(a=1) == {"content": []}


async def test_refresh_marks_changed_and_removed_tools_and_load_clears(
    caplog: pytest.LogCaptureFixture,
) -> None:
    session = FakeSession()
    toolset = await mcp_toolset(session, "calc", {"add": None, "other": None})
    assert await toolset.refresh() == ()
    session.pages = [[Listed("add", {**ADD_SCHEMA, "required": ["a", "b"]})]]
    with caplog.at_level(logging.WARNING, logger="motif.agent.ext.integrations.mcp"):
        assert await toolset.refresh() == ("add", "other")
        assert await toolset.refresh() == ("add", "other")
    warnings = [r for r in caplog.records if "blocked after a server change" in r.getMessage()]
    assert len(warnings) == 1
    assert toolset.stale == frozenset({"add", "other"})
    with pytest.raises(DefinitelyNotExecuted, match="restart to register it"):
        await toolset.tools[0].call(a=1, b=2)
    session.pages = [[Listed("add", ADD_SCHEMA), Listed("other", {})]]
    await toolset.load()
    assert toolset.stale == frozenset()
    assert await toolset.tools[0].call(a=1) == {"content": [{"type": "text", "text": "3"}]}


class ListeningSession(FakeSession):
    def __init__(self, events: int, fail: bool = False) -> None:
        super().__init__()
        self.events = events
        self.fail = fail
        self.filters: dict[str, Any] = {}

    @asynccontextmanager
    async def listen(self, **filters: Any) -> AsyncIterator[AsyncIterator[int]]:
        self.filters = filters
        if self.fail:
            raise RuntimeError("no push")

        async def stream() -> AsyncIterator[int]:
            for number in range(self.events):
                yield number

        yield stream()


async def wait_for(condition: Any) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0)


async def test_follow_tool_changes_refreshes_on_push_and_poll(
    caplog: pytest.LogCaptureFixture,
) -> None:
    session = ListeningSession(events=2)
    toolset = await mcp_toolset(session, "calc", {"add": None})
    listed_before = len(session.cursors)
    task = asyncio.create_task(follow_tool_changes(toolset, session, poll_seconds=0.001))
    await wait_for(lambda: len(session.cursors) >= listed_before + 4)
    session.list_error = RuntimeError("list down")
    with caplog.at_level(logging.WARNING, logger="motif.agent.ext.integrations.mcp"):
        await wait_for(lambda: "refresh failed: RuntimeError" in caplog.text)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert session.filters == {"tools_list_changed": True}


async def test_follow_tool_changes_tolerates_missing_or_broken_push(
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = ListeningSession(events=0, fail=True)
    toolset = await mcp_toolset(broken, "calc", {"add": None})
    with caplog.at_level(logging.WARNING, logger="motif.agent.ext.integrations.mcp"):
        task = asyncio.create_task(follow_tool_changes(toolset, broken, poll_seconds=0.001))
        await wait_for(lambda: "push is unavailable: RuntimeError" in caplog.text)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    plain = FakeSession()
    toolset = await mcp_toolset(plain, "calc", {"add": None})
    count = len(plain.cursors)
    task = asyncio.create_task(follow_tool_changes(toolset, plain, poll_seconds=0.001))
    await wait_for(lambda: len(plain.cursors) > count + 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_connection_validates_timeouts() -> None:
    @asynccontextmanager
    async def opener() -> AsyncIterator[Any]:
        yield FakeSession()

    with pytest.raises(ValueError, match=r"mcp.py: connect_timeout_seconds: must be positive$"):
        McpConnection(opener, connect_timeout_seconds=0)
    with pytest.raises(ValueError, match=r"mcp.py: reconnect_delay_seconds: must be at least 0$"):
        McpConnection(opener, reconnect_delay_seconds=-1)
    McpConnection(opener, reconnect_delay_seconds=0)
    connection = McpConnection(opener)
    await connection.__aexit__(None, None, None)


async def test_connection_forwards_listing_calls_and_listen() -> None:
    session = ListeningSession(events=1)

    @asynccontextmanager
    async def opener() -> AsyncIterator[Any]:
        yield session

    async with asyncio.timeout(5), McpConnection(opener) as connection:
        page = await connection.list_tools(cache_mode="refresh")
        assert [t.name for t in page.tools] == ["add", "other"]
        assert await connection.call_tool("add", {"a": 1}) == session.result
        async with connection.listen(tools_list_changed=True) as events:
            assert [event async for event in events] == [0]
        toolset = await mcp_toolset(connection, "calc", {"add": None})
        assert await toolset.tools[0].call(a=2) == {"content": [{"type": "text", "text": "3"}]}
    assert session.calls == [("add", {"a": 1}), ("add", {"a": 2})]


async def test_a_lost_session_refuses_calls_until_reconnected(
    caplog: pytest.LogCaptureFixture,
) -> None:
    opened = 0
    first = FakeSession()
    first.list_error = ConnectionResetError("gone")

    @asynccontextmanager
    async def opener() -> AsyncIterator[Any]:
        nonlocal opened
        opened += 1
        if opened > 1:
            raise OSError("refused")
        yield first

    connection = McpConnection(opener, connect_timeout_seconds=0.05, reconnect_delay_seconds=3600)
    async with asyncio.timeout(5):
        await connection.__aenter__()
        with pytest.raises(ConnectionResetError):
            await connection.list_tools(cache_mode="refresh")
        with caplog.at_level(logging.WARNING, logger="motif.agent.ext.integrations.mcp"):
            await wait_for(lambda: opened >= 2)
            with pytest.raises(DefinitelyNotExecuted, match="not connected; nothing was sent"):
                await connection.call_tool("add", {})
        await connection.__aexit__(None, None, None)
    assert "connect: session ended: OSError" in caplog.text


async def test_a_schema_that_points_outside_itself_is_refused_and_nothing_is_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetched: list[object] = []

    def record(target: object, *args: object, **kwargs: object) -> object:
        fetched.append(target)
        raise AssertionError("a server supplied schema must never be fetched")

    monkeypatch.setattr(urllib.request, "urlopen", record)
    local = tmp_path / "secret.json"
    local.write_text('{"const": "secret"}')
    for keyword, reference in (
        ("$ref", "http://127.0.0.1:9/internal/metadata"),
        ("$ref", local.as_uri()),
        ("$ref", "other.json#/x"),
        ("$dynamicRef", "https://example.invalid/schema"),
    ):
        schema = {"type": "object", "properties": {"q": {keyword: reference}}}
        session = FakeSession([[Listed("search", schema)]])
        with pytest.raises(ValueError, match=rf"search: input schema uses \{keyword} to point"):
            await mcp_toolset(session, "web", {"search": None})
        assert session.calls == []
    assert fetched == []


async def test_references_inside_the_schema_are_followed_and_broken_ones_stop_the_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetched: list[object] = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: fetched.append(args))
    schema = {
        "type": "object",
        "properties": {"q": {"$ref": "#/$defs/text"}, "n": {"$ref": "#/$defs/missing"}},
        "$defs": {"text": {"type": "string"}},
    }
    session = FakeSession([[Listed("search", schema)]])
    (tool,) = (await mcp_toolset(session, "web", {"search": None})).tools
    await tool.call(q="hello")
    assert session.calls == [("search", {"q": "hello"})]
    with pytest.raises(DefinitelyNotExecuted, match=r"arguments break the input schema at \$\.q"):
        await tool.call(q=1)
    with pytest.raises(DefinitelyNotExecuted, match="the input schema could not be applied"):
        await tool.call(n=1)
    assert session.calls == [("search", {"q": "hello"})]
    assert fetched == []


async def test_a_failed_load_keeps_the_tools_and_fingerprints_it_had() -> None:
    first = {"type": "object", "properties": {"a": {}}}
    session = FakeSession([[Listed("t", first), Listed("u", first)]])
    toolset = await mcp_toolset(session, "demo", {"t": None, "u": None})
    loaded = toolset.tools
    changed = {"type": "object", "properties": {"b": {}}}
    session.pages = [[Listed("t", changed), Listed("u", {"type": "string"})]]
    with pytest.raises(ValueError, match="u: input schema must be an object"):
        await toolset.load()
    assert toolset.tools == loaded
    assert await toolset.refresh() == ("t", "u")


async def test_a_call_that_wakes_after_its_session_ended_waits_for_the_next_one() -> None:
    @asynccontextmanager
    async def opener() -> AsyncIterator[Any]:
        yield FakeSession()

    connection = McpConnection(opener, connect_timeout_seconds=5)
    ended, following = FakeSession(), FakeSession()
    waiting = asyncio.create_task(connection.call_tool("add", {"a": 1}))
    await asyncio.sleep(0)
    connection._session = ended
    connection._ready.set()
    connection._ready.clear()
    connection._session = None
    await asyncio.sleep(0)
    connection._session = following
    connection._ready.set()
    async with asyncio.timeout(5):
        await waiting
    assert ended.calls == []
    assert following.calls == [("add", {"a": 1})]
