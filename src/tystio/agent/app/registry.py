import inspect
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, cast, overload

from tystio.agent.app.checks import CheckFunction, adapt_check
from tystio.agent.kernel.effects.state import RecoveryMode
from tystio.agent.kernel.operation import Route
from tystio.agent.sdk.agents.agent_calls import AgentRef
from tystio.agent.sdk.agents.decorators import agent, block
from tystio.agent.sdk.agents.nodes import NodeKind, node_spec_of, route_text
from tystio.agent.sdk.agents.registered import Registered, register
from tystio.agent.sdk.agents.tool_keys import KEYLESS_SCOPES, KeyScope, KeySource, ToolKey
from tystio.agent.sdk.agents.verifiers import FunctionVerifier
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.profile import Setting

MODULE = "app/registry.py"
RUN_ARGUMENTS = frozenset({"run_id", "principal"})
DEFAULT_ACTION = "call"
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class ToolDeclaration:
    registered: Registered[..., Any]
    named: bool
    keyed: bool

    @property
    def label(self) -> str:
        return route_text(self.registered.route)


@dataclass
class Declarations:
    tools: list[ToolDeclaration] = field(default_factory=list)
    checks: list[FunctionVerifier] = field(default_factory=list)
    agents: list[Callable[..., Any]] = field(default_factory=list)
    blocks: list[Callable[..., Any]] = field(default_factory=list)

    def copy(self) -> "Declarations":
        return Declarations(
            list(self.tools), list(self.checks), list(self.agents), list(self.blocks)
        )

    def add_tool(self, declaration: ToolDeclaration, owner: str) -> None:
        route = declaration.registered.route
        for held in self.tools:
            if held.registered.route == route:
                raise SdkError(f"{MODULE}: {owner}: tool {declaration.label} is already registered")
        self.tools.append(declaration)

    def add_check(self, check: FunctionVerifier, owner: str) -> None:
        identity = _identity(check)
        if any(_identity(held) == identity for held in self.checks):
            raise SdkError(
                f"{MODULE}: {owner}: check '{check.verifier_id}' for dimension "
                f"'{check.dimension_id}' is already registered"
            )
        self.checks.append(check)

    def add_agent(self, function: Callable[..., Any], owner: str) -> None:
        spec = node_spec_of(function)
        if spec is None:
            raise SdkError(f"{MODULE}: {owner}: {function!r} is not an @agent function")
        if any(_name_of(held) == spec.name for held in self.agents):
            raise SdkError(f"{MODULE}: {owner}: agent '{spec.name}' is already registered")
        taken = sorted(RUN_ARGUMENTS & set(inspect.signature(function).parameters))
        if taken:
            raise SdkError(
                f"{MODULE}: {owner}: agent '{spec.name}' takes {taken}, which App.run and "
                "App.arun keep for the run itself; rename the parameter"
            )
        self.agents.append(function)

    def add_block(self, function: Callable[..., Any], owner: str) -> None:
        role = _role_of(function)
        if role is not None and any(_role_of(held) == role for held in self.blocks):
            raise SdkError(f"{MODULE}: {owner}: block role '{role}' is already registered")
        self.blocks.append(function)


def _identity(check: FunctionVerifier) -> tuple[str, str, str]:
    return check.dimension_id, check.verifier_id, check.verifier_version


def _role_of(function: Callable[..., Any]) -> str | None:
    spec = node_spec_of(function)
    return None if spec is None else spec.role


def _name_of(function: Callable[..., Any]) -> str | None:
    spec = node_spec_of(function)
    return None if spec is None else spec.name


def routes_of(calls: Iterable[Any] | None) -> list[Route] | None:
    if calls is None:
        return None
    routes: list[Route] = []
    for item in calls:
        spec = node_spec_of(item)
        if spec is not None and spec.kind is NodeKind.REGISTERED and spec.route is not None:
            routes.append(spec.route)
        else:
            routes.append(item)
    return routes


def split_tool_name(name: str) -> tuple[str, str]:
    resource, separator, action = name.rpartition(".")
    if not separator or not resource or not action:
        raise SdkError(f"{MODULE}: tool: name '{name}' must be 'resource.action'")
    return resource, action


def declares_key(tool_key: ToolKey) -> bool:
    return tool_key.source is not None or tool_key.scope in KEYLESS_SCOPES


class ToolDecorator:
    def __init__(self, registrar: "Registrar", name: str | None, options: dict[str, Any]) -> None:
        self._registrar = registrar
        self._name = name
        self._options = options

    def __call__[**P, R](self, function: Callable[P, Awaitable[R]], /) -> Registered[P, R]:
        registrar = self._registrar
        if self._name is None:
            resource, action = function.__name__, DEFAULT_ACTION
        else:
            resource, action = split_tool_name(self._name)
        if registrar.namespace:
            resource = f"{registrar.namespace}.{resource}"
        registered = cast(Registered[P, R], register(resource, action, **self._options)(function))
        keyed = declares_key(registered.tool_key)
        registrar._declare_tool(ToolDeclaration(registered, self._name is not None, keyed))
        return registered


class Registrar:
    def __init__(
        self,
        namespace: str = "",
        *,
        requires: Iterable[str] = (),
        calls: Iterable[Any] | None = None,
    ) -> None:
        self.namespace = namespace
        self._requires = tuple(dict.fromkeys(requires))
        self._calls = routes_of(calls)
        self._declarations = Declarations()

    def _owner(self) -> str:
        return self.namespace or "app"

    def _ensure_open(self, what: str) -> None:
        return None

    def _admit_tool(self, declaration: ToolDeclaration) -> None:
        return None

    def _admit_block(self, wrapped: Callable[..., Any]) -> None:
        return None

    def _declare_tool(self, declaration: ToolDeclaration) -> None:
        self._ensure_open("tool")
        self._admit_tool(declaration)
        self._declarations.add_tool(declaration, self._owner())

    @overload
    def tool[**P, R](self, function: Callable[P, Awaitable[R]], /) -> Registered[P, R]: ...

    @overload
    def tool[**P, R](
        self,
        function: None = None,
        /,
        *,
        name: str | None = None,
        key: KeySource | None = None,
        key_scope: KeyScope | None = None,
        encode: Callable[[Any], Any] | None = None,
        decode: Callable[[Any], Any] | None = None,
        recovery: RecoveryMode | None = None,
        description: str | None = None,
    ) -> Callable[[Callable[P, Awaitable[R]]], Registered[P, R]]: ...

    def tool[**P, R](
        self,
        function: Callable[P, Awaitable[R]] | None = None,
        /,
        *,
        name: str | None = None,
        key: KeySource | None = None,
        key_scope: KeyScope | None = None,
        encode: Callable[[Any], Any] | None = None,
        decode: Callable[[Any], Any] | None = None,
        recovery: RecoveryMode | None = None,
        description: str | None = None,
    ) -> Any:
        options: dict[str, Any] = {
            "key": key,
            "key_scope": key_scope,
            "encode": encode,
            "decode": decode,
            "recovery": recovery,
            "description": description,
        }
        decorator = ToolDecorator(self, name, options)
        return decorator if function is None else decorator(function)

    def check(
        self,
        dimension: str,
        *,
        verifier_id: str | None = None,
        version: str = "1",
        description: str | None = None,
        needs_evidence: bool = False,
    ) -> Callable[[CheckFunction], FunctionVerifier]:
        def decorate(function: CheckFunction) -> FunctionVerifier:
            self._ensure_open("check")
            check = FunctionVerifier(
                adapt_check(function, dimension),
                dimension,
                verifier_id or function.__name__,
                version,
                description=description,
                mediated=False,
                needs_evidence=needs_evidence,
            )
            self._declarations.add_check(check, self._owner())
            return check

        return decorate

    @overload
    def agent[**P, R](
        self, function: Callable[P, Awaitable[R]], /
    ) -> Callable[P, Awaitable[R]]: ...

    @overload
    def agent[**P, R](
        self,
        function: None = None,
        /,
        *,
        requires: Iterable[str] = (),
        description: str | None = None,
        calls: Iterable[Any] | None = None,
        calls_agents: Iterable[AgentRef] | None = None,
        delegates_to: Iterable[AgentRef] | None = None,
    ) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]: ...

    def agent[**P, R](
        self,
        function: Callable[P, Awaitable[R]] | None = None,
        /,
        *,
        requires: Iterable[str] = (),
        description: str | None = None,
        calls: Iterable[Any] | None = None,
        calls_agents: Iterable[AgentRef] | None = None,
        delegates_to: Iterable[AgentRef] | None = None,
    ) -> Any:
        def decorate(target: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
            self._ensure_open("agent")
            declared = routes_of(calls)
            wrapped = agent(
                requires=(*self._requires, *requires),
                description=description,
                calls=self._calls if declared is None else declared,
                calls_agents=calls_agents,
                delegates_to=delegates_to,
            )(target)
            self._declarations.add_agent(wrapped, self._owner())
            return wrapped

        return decorate if function is None else decorate(function)

    @overload
    def block[**P, R](
        self, function: Callable[P, Awaitable[R]], /
    ) -> Callable[P, Awaitable[R]]: ...

    @overload
    def block[**P, R](
        self,
        function: None = None,
        /,
        *,
        grants: Iterable[str] = (),
        role: str | None = None,
        description: str | None = None,
        calls: Iterable[Any] | None = None,
        settings: Iterable[Setting[Any]] = (),
    ) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]: ...

    def block[**P, R](
        self,
        function: Callable[P, Awaitable[R]] | None = None,
        /,
        *,
        grants: Iterable[str] = (),
        role: str | None = None,
        description: str | None = None,
        calls: Iterable[Any] | None = None,
        settings: Iterable[Setting[Any]] = (),
    ) -> Any:
        def decorate(target: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
            self._ensure_open("block")
            declared = routes_of(calls)
            wrapped = block(
                grants=grants,
                role=role,
                description=description,
                calls=self._calls if declared is None else declared,
                settings=settings,
            )(target)
            self._admit_block(wrapped)
            self._declarations.add_block(wrapped, self._owner())
            return wrapped

        return decorate if function is None else decorate(function)
