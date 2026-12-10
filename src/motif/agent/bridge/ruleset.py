import re
from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType
from typing import Any, Literal

from motif.agent.bridge.contract import RequestRefused

MODULE = "bridge/ruleset.py"
DEFAULT_CLIENT_TYPES = frozenset({"function", "custom"})
NO_NESTED_KEYS: Mapping[str, AbstractSet[str]] = MappingProxyType({})
NO_SERVER_TOOLS: Mapping[str, AbstractSet[str]] = MappingProxyType({})

ToolClass = Literal["client", "untyped", "server"]


def refusal(module: str, target: str, reason: str) -> RequestRefused:
    return RequestRefused(f"{module}: {target}: {reason}")


def compile_pattern(pattern: str, where: str, *, module: str = MODULE) -> re.Pattern[str]:
    try:
        return re.compile(pattern)
    except re.error as error:
        raise ValueError(f"{module}: {where}: invalid regular expression: {error}") from error


def non_empty(value: str, where: str, *, module: str = MODULE) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{module}: {where}: must be a non-empty string")
    return value


def _frozen_sets(mapping: Mapping[str, AbstractSet[str]]) -> Mapping[str, AbstractSet[str]]:
    return MappingProxyType({name: frozenset(values) for name, values in mapping.items()})


def _check_query(described: Mapping[str, Any], keys: AbstractSet[str]) -> None:
    unknown = sorted({str(name) for name, _ in described.get("query") or ()} - keys)
    if unknown:
        raise refusal(MODULE, "query", f"{unknown} are not allowed query parameters")


@dataclass(frozen=True)
class ToolRules:
    key: str = "tools"
    client_types: AbstractSet[str] = DEFAULT_CLIENT_TYPES
    untyped_client: bool = False
    kind_field: str = "type"
    strip_pattern: str | None = None
    server: Mapping[str, AbstractSet[str]] = NO_SERVER_TOOLS

    def __post_init__(self) -> None:
        non_empty(self.key, "key")
        non_empty(self.kind_field, "kind_field")
        if self.strip_pattern is not None:
            compile_pattern(self.strip_pattern, "strip_pattern")
        object.__setattr__(self, "client_types", frozenset(self.client_types))
        object.__setattr__(self, "server", _frozen_sets(self.server))

    @cached_property
    def _strip(self) -> re.Pattern[str] | None:
        return None if self.strip_pattern is None else re.compile(self.strip_pattern)

    def classify(self, declaration: Any) -> tuple[ToolClass, str] | None:
        if not isinstance(declaration, Mapping):
            return None
        kind = declaration.get(self.kind_field)
        if kind is None:
            return ("untyped", "")
        if not isinstance(kind, str):
            return None
        if kind in self.client_types:
            return ("client", kind)
        stripped = kind if self._strip is None else self._strip.sub("", kind)
        return ("server", stripped)

    def check(self, body: Mapping[str, Any]) -> None:
        declarations = body.get(self.key)
        if declarations is None:
            return
        if not isinstance(declarations, list):
            raise refusal(MODULE, self.key, "must be a JSON array")
        servers: list[tuple[str, Mapping[str, Any]]] = []
        for declaration in declarations:
            classified = self.classify(declaration)
            if classified is None:
                raise refusal(
                    MODULE,
                    self.key,
                    f"declarations must be JSON objects whose '{self.kind_field}' is a string",
                )
            tool_class, name = classified
            if tool_class == "untyped" and not self.untyped_client:
                raise refusal(
                    MODULE, self.key, f"declaration without '{self.kind_field}' is not allowed"
                )
            if tool_class == "server":
                servers.append((name, declaration))
        for name, declaration in servers:
            self._check_server_tool(name, declaration)

    def _check_server_tool(self, name: str, declaration: Mapping[str, Any]) -> None:
        required = self.server.get(name)
        if required is None:
            raise refusal(MODULE, "tools", f"server tool '{name}' is not allowed")
        missing = sorted(field for field in required if not declaration.get(field))
        if missing:
            raise refusal(
                MODULE, "tools", f"'{declaration.get('type')}' needs {missing} to be allowed"
            )


NO_SERVER_TOOL_RULES = ToolRules(untyped_client=True)


@dataclass(frozen=True)
class Endpoint:
    """A ``tools`` body key without ``tools`` rules allows client tools only, no server tool."""

    method: str
    path: str
    pattern: bool = False
    bodyless: bool = False
    body_keys: frozenset[str] = frozenset()
    nested_keys: Mapping[str, AbstractSet[str]] = NO_NESTED_KEYS
    betas: AbstractSet[str] = frozenset()
    tools: ToolRules | None = None
    query_keys: AbstractSet[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "method", non_empty(self.method, "method").upper())
        non_empty(self.path, "path")
        if not self.pattern and not self.path.startswith("/"):
            raise ValueError(f"{MODULE}: path: '{self.path}' must start with '/'")
        if self.pattern:
            compile_pattern(self.path, "path_pattern")
        object.__setattr__(self, "body_keys", frozenset(self.body_keys))
        object.__setattr__(self, "nested_keys", _frozen_sets(self.nested_keys))
        object.__setattr__(self, "betas", frozenset(self.betas))
        object.__setattr__(self, "query_keys", frozenset(self.query_keys))

    @cached_property
    def _regex(self) -> re.Pattern[str]:
        return re.compile(self.path)

    @property
    def identity(self) -> tuple[str, bool, str]:
        return (self.method, self.pattern, self.path)

    @property
    def label(self) -> str:
        return f"{self.method} {'~' if self.pattern else ''}{self.path}"

    def matches(self, method: str, path: str) -> bool:
        if method.upper() != self.method:
            return False
        return self._regex.fullmatch(path) is not None if self.pattern else path == self.path

    def check(
        self, betas: Iterable[str], body: Mapping[str, Any], described: Mapping[str, Any]
    ) -> None:
        unknown_betas = sorted(set(betas) - self.betas)
        if unknown_betas:
            raise refusal(MODULE, "betas", f"{unknown_betas} are not allowed")
        _check_query(described, self.query_keys)
        unknown_fields = sorted(set(body) - self.body_keys)
        if unknown_fields:
            raise refusal(MODULE, "body", f"{unknown_fields} are not allowed request fields")
        for key, allowed_keys in self.nested_keys.items():
            if key not in body:
                continue
            value = body[key]
            if not isinstance(value, Mapping):
                raise refusal(MODULE, f"body.{key}", "must be a JSON object")
            unknown = sorted(set(value) - allowed_keys)
            if unknown:
                raise refusal(MODULE, f"body.{key}", f"{unknown} are not allowed fields")
        tools = self.tools
        if tools is None and NO_SERVER_TOOL_RULES.key in self.body_keys:
            tools = NO_SERVER_TOOL_RULES
        if tools is not None:
            tools.check(body)

    def facts(self) -> frozenset[str]:
        head = self.label
        found = {f"path: {head}"}
        if self.bodyless:
            found.add(f"bodyless: {head}")
        found.update(f"body_key: {head}: {key}" for key in self.body_keys)
        for key, inner_keys in self.nested_keys.items():
            found.add(f"nested_object: {head}: {key}")
            found.update(f"nested_key: {head}: {key}.{inner}" for inner in inner_keys)
        found.update(f"beta: {head}: {beta}" for beta in self.betas)
        found.update(f"query_key: {head}: {key}" for key in self.query_keys)
        if self.tools is not None:
            tools = self.tools
            found.add(
                f"tool config: {head}: key={tools.key} kind_field={tools.kind_field} "
                f"strip={tools.strip_pattern} untyped_client={tools.untyped_client}"
            )
            found.update(f"tool client_type: {head}: {kind}" for kind in tools.client_types)
            for kind, required in tools.server.items():
                found.add(f"tool server: {head}: {kind}")
                found.update(f"tool required: {head}: {kind}.{name}" for name in required)
        return frozenset(found)


def _object_body(described: Mapping[str, Any], matching: tuple[Endpoint, ...]) -> dict[str, Any]:
    if not matching:
        raise refusal(MODULE, "path", f"{described['method']} {described['path']} is not allowed")
    _check_query(described, frozenset[str]().union(*(found.query_keys for found in matching)))
    body = described["body"]
    if not isinstance(body, dict):
        raise refusal(MODULE, "body", "must be a JSON object")
    return body


@dataclass(frozen=True)
class RulesetDiff:
    added: tuple[str, ...]
    removed: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return not self.added and not self.removed


@dataclass(frozen=True)
class Ruleset:
    endpoints: tuple[Endpoint, ...]

    def __post_init__(self) -> None:
        seen: set[tuple[str, bool, str]] = set()
        for index, endpoint in enumerate(self.endpoints):
            if endpoint.identity in seen:
                raise ValueError(f"{MODULE}: endpoints[{index}]: duplicates an earlier entry")
            seen.add(endpoint.identity)
        object.__setattr__(
            self, "endpoints", tuple(sorted(self.endpoints, key=lambda found: found.identity))
        )

    def check(self, described: Mapping[str, Any]) -> None:
        method, path = str(described["method"]), described["path"]
        matching = tuple(found for found in self.endpoints if found.matches(method, path))
        bodyless = tuple(found for found in matching if found.bodyless)
        if described["body"] is None and bodyless:
            candidates, body = bodyless, {}
        else:
            candidates, body = matching, _object_body(described, matching)
        failures: list[RequestRefused] = []
        for endpoint in candidates:
            try:
                endpoint.check(described.get("betas", ()), body, described)
            except RequestRefused as error:
                failures.append(error)
            else:
                return
        if failures:
            raise failures[0]
        raise refusal(MODULE, "path", f"{method} {path} is not allowed")

    def facts(self) -> frozenset[str]:
        return frozenset().union(*(endpoint.facts() for endpoint in self.endpoints))

    def diff(self, other: "Ruleset") -> RulesetDiff:
        before, after = self.facts(), other.facts()
        return RulesetDiff(
            added=tuple(sorted(after - before)), removed=tuple(sorted(before - after))
        )


__all__ = ["Endpoint", "Ruleset", "RulesetDiff", "ToolRules"]
