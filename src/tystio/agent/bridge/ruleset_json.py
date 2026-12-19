import json
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from typing import Any

from tystio.agent.bridge.ruleset import (
    DEFAULT_CLIENT_TYPES,
    Endpoint,
    Ruleset,
    ToolRules,
    compile_pattern,
    non_empty,
)
from tystio.agent.kernel.digest import strict_json

MODULE = "bridge/ruleset_json.py"
VERSION = 1


def ruleset_to_json(ruleset: Ruleset) -> str:
    return json.dumps(
        {"version": VERSION, "endpoints": [_endpoint_data(found) for found in ruleset.endpoints]},
        indent=2,
        ensure_ascii=False,
    )


def ruleset_from_json(text: str | bytes) -> Ruleset:
    try:
        data = strict_json(text)
    except ValueError as error:
        raise ValueError(f"{MODULE}: ruleset: not valid JSON: {error}") from error
    data = _object(data, "ruleset", {"version", "endpoints"})
    version = data.get("version")
    if type(version) is not int or version != VERSION:
        raise ValueError(f"{MODULE}: ruleset.version: must be {VERSION}")
    endpoints = data.get("endpoints")
    if not isinstance(endpoints, list):
        raise ValueError(f"{MODULE}: ruleset.endpoints: must be a list")
    return Ruleset(
        tuple(
            _endpoint_from(item, f"ruleset.endpoints[{index}]")
            for index, item in enumerate(endpoints)
        )
    )


def _object(value: Any, where: str, keys: AbstractSet[str]) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{MODULE}: {where}: must be a JSON object")
    unknown = sorted(set(value) - keys)
    if unknown:
        raise ValueError(f"{MODULE}: {where}: unknown keys {unknown}")
    return value


def _text_list(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{MODULE}: {where}: must be a list of strings")
    return value


def _flag(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{MODULE}: {where}: must be true or false")
    return value


def _sets_by_name(value: Any, where: str) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        raise ValueError(f"{MODULE}: {where}: must be a JSON object")
    return {
        non_empty(name, f"{where}.{name}", module=MODULE): _text_list(items, f"{where}.{name}")
        for name, items in value.items()
    }


def _endpoint_data(endpoint: Endpoint) -> dict[str, Any]:
    data: dict[str, Any] = {"method": endpoint.method}
    data["path_pattern" if endpoint.pattern else "path"] = endpoint.path
    data["bodyless"] = endpoint.bodyless
    data["body_keys"] = sorted(endpoint.body_keys)
    data["nested_keys"] = {
        key: sorted(endpoint.nested_keys[key]) for key in sorted(endpoint.nested_keys)
    }
    data["betas"] = sorted(endpoint.betas)
    data["query_keys"] = sorted(endpoint.query_keys)
    tools = endpoint.tools
    data["tools"] = (
        None
        if tools is None
        else {
            "key": tools.key,
            "kind_field": tools.kind_field,
            "strip_pattern": tools.strip_pattern,
            "client_types": sorted(tools.client_types),
            "untyped_client": tools.untyped_client,
            "server": {kind: sorted(tools.server[kind]) for kind in sorted(tools.server)},
        }
    )
    return data


def _endpoint_from(item: Any, where: str) -> Endpoint:
    data = _object(
        item,
        where,
        {
            "method",
            "path",
            "path_pattern",
            "bodyless",
            "body_keys",
            "nested_keys",
            "betas",
            "query_keys",
            "tools",
        },
    )
    if ("path" in data) == ("path_pattern" in data):
        raise ValueError(f"{MODULE}: {where}: needs exactly one of path or path_pattern")
    pattern = "path_pattern" in data
    path_name = "path_pattern" if pattern else "path"
    path = non_empty(data[path_name], f"{where}.{path_name}", module=MODULE)
    if pattern:
        compile_pattern(path, f"{where}.path_pattern", module=MODULE)
    tools = data.get("tools")
    return Endpoint(
        non_empty(data.get("method", ""), f"{where}.method", module=MODULE),
        path,
        pattern=pattern,
        bodyless=_flag(data.get("bodyless", False), f"{where}.bodyless"),
        body_keys=frozenset(_text_list(data.get("body_keys", []), f"{where}.body_keys")),
        nested_keys={
            key: frozenset(values)
            for key, values in _sets_by_name(
                data.get("nested_keys", {}), f"{where}.nested_keys"
            ).items()
        },
        betas=frozenset(_text_list(data.get("betas", []), f"{where}.betas")),
        tools=None if tools is None else _tools_from(tools, f"{where}.tools"),
        query_keys=frozenset(_text_list(data.get("query_keys", []), f"{where}.query_keys")),
    )


def _tools_from(item: Any, where: str) -> ToolRules:
    data = _object(
        item,
        where,
        {"key", "kind_field", "strip_pattern", "client_types", "untyped_client", "server"},
    )
    strip = data.get("strip_pattern")
    if strip is not None:
        where_strip = f"{where}.strip_pattern"
        compile_pattern(non_empty(strip, where_strip, module=MODULE), where_strip, module=MODULE)
    return ToolRules(
        key=non_empty(data.get("key", "tools"), f"{where}.key", module=MODULE),
        kind_field=non_empty(data.get("kind_field", "type"), f"{where}.kind_field", module=MODULE),
        strip_pattern=strip,
        client_types=frozenset(
            _text_list(
                data.get("client_types", sorted(DEFAULT_CLIENT_TYPES)), f"{where}.client_types"
            )
        ),
        untyped_client=_flag(data.get("untyped_client", False), f"{where}.untyped_client"),
        server={
            kind: frozenset(required)
            for kind, required in _sets_by_name(data.get("server", {}), f"{where}.server").items()
        },
    )


__all__ = ["ruleset_from_json", "ruleset_to_json"]
