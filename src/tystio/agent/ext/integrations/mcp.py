import asyncio
import inspect
import json
import keyword
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Literal, Protocol, Self

from tystio.agent.kernel.checks import require_count, require_nonempty_text
from tystio.agent.kernel.digest import canonical_json
from tystio.agent.kernel.effects.errors import DefinitelyNotExecuted
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.sdk.errors import install_hint

MODULE = "ext/integrations/mcp.py"
INSTALL_HINT = install_hint("mcp")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
DEFAULT_MAX_RESULT_BYTES = 1024 * 1024
DEFAULT_CONNECT_TIMEOUT_SECONDS = 10.0
DEFAULT_RECONNECT_DELAY_SECONDS = 1.0
DEFAULT_POLL_SECONDS = 60.0
MAX_LIST_PAGES = 50
SESSION_LOST_CODES = frozenset({-32000, -32001})
INVALID_REQUEST = -32600
SESSION_TERMINATED = "session terminated"
REFERENCE_KEYWORDS = frozenset({"$ref", "$dynamicRef", "$recursiveRef"})
LOCAL_REFERENCE_PREFIX = "#"

try:
    from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
    from jsonschema.exceptions import SchemaError  # type: ignore[import-untyped]
    from referencing import Registry
except ImportError as error:
    raise ImportError(f"{MODULE}: jsonschema: package is not installed; {INSTALL_HINT}") from error

ToolCheck = Callable[[Mapping[str, Any]], None]
ToolCall = Callable[..., Awaitable[dict[str, Any]]]
SessionOpener = Callable[[], AbstractAsyncContextManager[Any]]
CacheMode = Literal["use", "refresh", "bypass"]


class McpSession(Protocol):
    async def list_tools(
        self, *, cursor: str | None = None, cache_mode: CacheMode = "use"
    ) -> Any: ...

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any: ...


class McpToolFailed(Exception): ...


@dataclass(frozen=True)
class McpTool:
    resource: str
    action: str
    description: str
    input_schema: Mapping[str, Any]
    call: ToolCall

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "resource", self.resource)
        require_nonempty_text(MODULE, "action", self.action)

    @property
    def permission(self) -> Permission:
        return Permission(self.resource, self.action)


def _jsonable(item: Any) -> Any:
    dump = getattr(item, "model_dump", None)
    return dump(mode="json", exclude_none=True) if callable(dump) else item


def _fingerprint(tool_name: str, schema: Any) -> str:
    try:
        return canonical_json(schema)
    except (TypeError, ValueError, RecursionError):
        raise ValueError(f"{MODULE}: {tool_name}: input schema is not a JSON value") from None


def _changed(tool_name: str, offered: Mapping[str, Any], fingerprint: str) -> bool:
    """A tool that is gone or whose schema is no longer a JSON value counts as changed."""
    if tool_name not in offered:
        return True
    try:
        return _fingerprint(tool_name, offered[tool_name].input_schema) != fingerprint
    except ValueError:
        return True


def _outside_reference(schema: Any) -> str | None:
    """The first keyword that would make a validator look outside the schema, if any."""
    pending = [schema]
    while pending:
        node = pending.pop()
        if isinstance(node, Mapping):
            for keyword, value in node.items():
                if (
                    keyword in REFERENCE_KEYWORDS
                    and isinstance(value, str)
                    and not value.startswith(LOCAL_REFERENCE_PREFIX)
                ):
                    return str(keyword)
                pending.append(value)
        elif isinstance(node, list | tuple):
            pending.extend(node)
    return None


def _parameters(tool_name: str, schema: Any) -> list[inspect.Parameter]:
    if not isinstance(schema, Mapping) or schema.get("type", "object") != "object":
        raise ValueError(f"{MODULE}: {tool_name}: input schema must be an object")
    outside = _outside_reference(schema)
    if outside is not None:
        raise ValueError(
            f"{MODULE}: {tool_name}: input schema uses {outside} to point outside itself; "
            "only references that start with '#' are followed, nothing is fetched"
        )
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as invalid:
        raise ValueError(
            f"{MODULE}: {tool_name}: input schema is not valid JSON Schema ({invalid.validator})"
        ) from None
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or ())
    parameters: list[inspect.Parameter] = []
    for name in properties:
        if not str(name).isidentifier() or keyword.iskeyword(name):
            raise ValueError(f"{MODULE}: {tool_name}: argument '{name}' is not a Python identifier")
        default = inspect.Parameter.empty if name in required else None
        parameters.append(inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=default))
    return parameters


async def _listed_tools(session: McpSession) -> dict[str, Any]:
    tools: dict[str, Any] = {}
    cursor: str | None = None
    for _ in range(MAX_LIST_PAGES):
        page = await session.list_tools(cursor=cursor, cache_mode="refresh")
        for tool in page.tools:
            tools[str(tool.name)] = tool
        cursor = getattr(page, "next_cursor", None)
        if not cursor:
            return tools
    raise ValueError(f"{MODULE}: list_tools: more than {MAX_LIST_PAGES} pages")


def _refuse_before_dispatch(
    target: str, validator: Any, check: ToolCheck | None, chosen: dict[str, Any]
) -> None:
    """Raises DefinitelyNotExecuted for arguments the schema or the input check refuses."""
    try:
        invalid = next(iter(validator.iter_errors(chosen)), None)
    except Exception as unresolved:
        raise DefinitelyNotExecuted(
            f"{MODULE}: {target}: the input schema could not be applied "
            f"({type(unresolved).__name__})"
        ) from unresolved
    if invalid is not None:
        raise DefinitelyNotExecuted(
            f"{MODULE}: {target}: arguments break the input schema at {invalid.json_path} "
            f"({invalid.validator})"
        )
    if check is not None:
        try:
            check(chosen)
        except Exception as refused:
            raise DefinitelyNotExecuted(
                f"{MODULE}: {target}: input check refused the call"
            ) from refused


def _reply_of(target: str, result: Any, max_result_bytes: int) -> dict[str, Any]:
    if getattr(result, "is_error", False):
        raise McpToolFailed(f"{MODULE}: {target}: the server reported an error")
    reply: dict[str, Any] = {"content": [_jsonable(item) for item in result.content or ()]}
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        reply["structured"] = _jsonable(structured)
    size = len(json.dumps(reply, ensure_ascii=False).encode("utf-8"))
    if size > max_result_bytes:
        raise McpToolFailed(
            f"{MODULE}: {target}: result of {size} bytes exceeds {max_result_bytes}"
        )
    return reply


class McpToolset:
    def __init__(
        self,
        session: McpSession,
        resource: str,
        allow: Mapping[str, ToolCheck | None],
        *,
        max_result_bytes: int = DEFAULT_MAX_RESULT_BYTES,
    ) -> None:
        if not NAME.fullmatch(resource) or "." in resource:
            raise ValueError(f"{MODULE}: resource: '{resource}' must match [A-Za-z][A-Za-z0-9_-]")
        require_count(MODULE, "max_result_bytes", max_result_bytes, at_least=1)
        for name in allow:
            if not NAME.fullmatch(name):
                raise ValueError(f"{MODULE}: {resource}: tool name '{name}' is not a route name")
        self._session = session
        self._resource = resource
        self._allow = dict(allow)
        self._max_result_bytes = max_result_bytes
        self._fingerprints: dict[str, str] = {}
        self._stale: set[str] = set()
        self._tools: tuple[McpTool, ...] = ()

    @property
    def tools(self) -> tuple[McpTool, ...]:
        return self._tools

    @property
    def stale(self) -> frozenset[str]:
        return frozenset(self._stale)

    async def load(self) -> tuple[McpTool, ...]:
        offered = await _listed_tools(self._session)
        missing = sorted(set(self._allow) - set(offered))
        if missing:
            raise ValueError(f"{MODULE}: allow: {missing} are not offered by {self._resource}")
        tools: list[McpTool] = []
        fingerprints: dict[str, str] = {}
        for name in sorted(self._allow):
            listed = offered[name]
            schema = listed.input_schema
            fingerprints[name] = _fingerprint(name, schema)
            call = self._caller(name, schema)
            description = str(listed.description or "")
            tools.append(McpTool(self._resource, name, description, schema, call))
        self._fingerprints = fingerprints
        self._tools = tuple(tools)
        self._stale.clear()
        return self._tools

    async def refresh(self) -> tuple[str, ...]:
        offered = await _listed_tools(self._session)
        changed = {
            name
            for name, fingerprint in self._fingerprints.items()
            if _changed(name, offered, fingerprint)
        }
        if changed != self._stale:
            logging.getLogger(__name__).warning(
                "%s: refresh: %s tools blocked after a server change: %s",
                MODULE,
                self._resource,
                sorted(changed),
            )
        self._stale = changed
        return tuple(sorted(changed))

    def _caller(self, tool_name: str, schema: Mapping[str, Any]) -> ToolCall:
        parameters = _parameters(tool_name, schema)
        validator = Draft202012Validator(schema, registry=Registry())
        check = self._allow[tool_name]
        target = f"{self._resource}.{tool_name}"

        async def call(**arguments: Any) -> dict[str, Any]:
            if tool_name in self._stale:
                raise DefinitelyNotExecuted(
                    f"{MODULE}: {target}: the tool changed on the server; restart to register it"
                )
            chosen = {name: value for name, value in arguments.items() if value is not None}
            _refuse_before_dispatch(target, validator, check, chosen)
            result = await self._session.call_tool(tool_name, chosen)
            return _reply_of(target, result, self._max_result_bytes)

        identifier = re.sub(r"\W", "_", tool_name)
        call.__name__ = f"mcp_{identifier}"
        call.__qualname__ = f"{self._resource}.{identifier}"
        call.__doc__ = None
        setattr(call, "__signature__", inspect.Signature(parameters))  # noqa: B010 -- a function's __signature__ is not a declared attribute
        return call


async def mcp_toolset(
    session: McpSession,
    resource: str,
    allow: Mapping[str, ToolCheck | None],
    *,
    max_result_bytes: int = DEFAULT_MAX_RESULT_BYTES,
) -> McpToolset:
    toolset = McpToolset(session, resource, allow, max_result_bytes=max_result_bytes)
    await toolset.load()
    return toolset


async def mcp_tools(
    session: McpSession,
    resource: str,
    allow: Mapping[str, ToolCheck | None],
    *,
    max_result_bytes: int = DEFAULT_MAX_RESULT_BYTES,
) -> tuple[McpTool, ...]:
    toolset = await mcp_toolset(session, resource, allow, max_result_bytes=max_result_bytes)
    return toolset.tools


async def _refresh_quietly(toolset: McpToolset) -> None:
    try:
        await toolset.refresh()
    except Exception as error:  # noqa: BLE001 -- a failed refresh is logged and the next one retries
        logging.getLogger(__name__).warning(
            "%s: follow_tool_changes: refresh failed: %s", MODULE, type(error).__name__
        )


async def _poll(toolset: McpToolset, poll_seconds: float) -> None:
    while True:
        await asyncio.sleep(poll_seconds)
        await _refresh_quietly(toolset)


async def _listen(toolset: McpToolset, session: Any) -> None:
    listen = getattr(session, "listen", None)
    if not callable(listen):
        return
    try:
        async with listen(tools_list_changed=True) as events:
            async for _ in events:
                await _refresh_quietly(toolset)
    except Exception as error:  # noqa: BLE001 -- without push the poller keeps the tools fresh
        logging.getLogger(__name__).warning(
            "%s: follow_tool_changes: push is unavailable: %s", MODULE, type(error).__name__
        )


async def follow_tool_changes(
    toolset: McpToolset, session: Any, *, poll_seconds: float = DEFAULT_POLL_SECONDS
) -> None:
    await asyncio.gather(_listen(toolset, session), _poll(toolset, poll_seconds))


def _session_lost(error: Exception) -> bool:
    try:
        from mcp import MCPError
    except ImportError:
        return True
    if not isinstance(error, MCPError) or error.code in SESSION_LOST_CODES:
        return True
    message = str(getattr(error, "message", "") or error).lower()
    return error.code == INVALID_REQUEST and SESSION_TERMINATED in message


class McpConnection:
    def __init__(
        self,
        open_session: SessionOpener,
        *,
        connect_timeout_seconds: float = DEFAULT_CONNECT_TIMEOUT_SECONDS,
        reconnect_delay_seconds: float = DEFAULT_RECONNECT_DELAY_SECONDS,
    ) -> None:
        if connect_timeout_seconds <= 0:
            raise ValueError(f"{MODULE}: connect_timeout_seconds: must be positive")
        if reconnect_delay_seconds < 0:
            raise ValueError(f"{MODULE}: reconnect_delay_seconds: must be at least 0")
        self._open_session = open_session
        self._connect_timeout = connect_timeout_seconds
        self._reconnect_delay = reconnect_delay_seconds
        self._session: Any = None
        self._ready = asyncio.Event()
        self._broken = asyncio.Event()
        self._closing = False
        self._in_session = False
        self._owner: asyncio.Task[None] | None = None

    async def __aenter__(self) -> Self:
        self._owner = asyncio.create_task(self._own())
        try:
            await asyncio.wait_for(self._ready.wait(), self._connect_timeout)
        except TimeoutError:
            await self._stop()
            raise ConnectionError(
                f"{MODULE}: connect: no session within {self._connect_timeout}s"
            ) from None
        except BaseException:
            await self._stop()
            raise
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self._stop()

    async def list_tools(self, *, cursor: str | None = None, cache_mode: CacheMode = "use") -> Any:
        session = await self._current()
        try:
            return await session.list_tools(cursor=cursor, cache_mode=cache_mode)
        except Exception as error:
            self._mark_broken_by(error, session)
            raise

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        session = await self._current()
        try:
            return await session.call_tool(name, arguments)
        except Exception as error:
            self._mark_broken_by(error, session)
            raise

    @asynccontextmanager
    async def listen(self, **filters: Any) -> AsyncIterator[Any]:
        session = await self._current()
        async with session.listen(**filters) as events:
            yield events

    def _mark_broken_by(self, error: Exception, session: Any) -> None:
        """Only the current session is torn down; a late error from a replaced one is ignored."""
        if session is self._session and _session_lost(error):
            self._ready.clear()
            self._broken.set()

    async def _current(self) -> Any:
        """The open session; one that ended between the wake and now is waited out again."""
        try:
            async with asyncio.timeout(self._connect_timeout):
                while True:
                    await self._ready.wait()
                    if self._ready.is_set():
                        return self._session
        except TimeoutError:
            raise DefinitelyNotExecuted(
                f"{MODULE}: call: the MCP server is not connected; nothing was sent"
            ) from None

    async def _own(self) -> None:
        while not self._closing:
            opened = False
            try:
                async with self._open_session() as session:
                    opened = True
                    self._in_session = True
                    self._session = session
                    self._ready.set()
                    await self._broken.wait()
            except Exception as error:  # noqa: BLE001 -- a lost session is logged and the loop opens a new one
                logging.getLogger(__name__).warning(
                    "%s: connect: session ended: %s", MODULE, type(error).__name__
                )
            finally:
                self._in_session = False
                self._ready.clear()
                self._broken.clear()
                self._session = None
            if not self._closing and not opened:
                await asyncio.sleep(self._reconnect_delay)

    async def _stop(self) -> None:
        self._closing = True
        self._broken.set()
        owner, self._owner = self._owner, None
        if owner is None:
            return
        if not self._in_session:
            owner.cancel()
        try:
            done, _ = await asyncio.wait({owner}, timeout=self._connect_timeout)
            if not done:
                owner.cancel()
                await asyncio.wait({owner})
        except BaseException:
            owner.cancel()
            raise


__all__ = [
    "MAX_LIST_PAGES",
    "CacheMode",
    "McpConnection",
    "McpSession",
    "McpTool",
    "McpToolFailed",
    "McpToolset",
    "SessionOpener",
    "ToolCall",
    "ToolCheck",
    "follow_tool_changes",
    "mcp_tools",
    "mcp_toolset",
]
