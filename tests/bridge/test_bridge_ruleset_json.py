import json
from typing import Any

import pytest

from tystio.agent.bridge.ruleset import Endpoint, Ruleset, ToolRules
from tystio.agent.bridge.ruleset_json import ruleset_from_json, ruleset_to_json

FULL = Ruleset(
    (
        Endpoint(
            "POST",
            "/v1/messages",
            body_keys=frozenset({"model", "tools", "metadata"}),
            nested_keys={"metadata": {"user_id"}},
            betas={"files-api"},
            query_keys={"beta"},
            tools=ToolRules(
                key="tools",
                kind_field="type",
                strip_pattern=r"_\d{8}$",
                client_types={"function"},
                untyped_client=True,
                server={"mcp": {"authorization_token"}, "web_search": set()},
            ),
        ),
        Endpoint("GET", r"/v1/models/[^/]+", pattern=True, bodyless=True),
    )
)


def test_a_ruleset_round_trips_through_json() -> None:
    text = ruleset_to_json(FULL)
    assert ruleset_from_json(text) == FULL
    assert ruleset_from_json(text.encode("utf-8")) == FULL
    assert ruleset_from_json(text).diff(FULL).empty


def test_the_json_form_is_versioned_sorted_and_explicit() -> None:
    data = json.loads(ruleset_to_json(FULL))
    assert data["version"] == 1
    models, messages = data["endpoints"]
    assert models == {
        "method": "GET",
        "path_pattern": "/v1/models/[^/]+",
        "bodyless": True,
        "body_keys": [],
        "nested_keys": {},
        "betas": [],
        "query_keys": [],
        "tools": None,
    }
    assert messages["path"] == "/v1/messages"
    assert messages["body_keys"] == ["metadata", "model", "tools"]
    assert messages["tools"] == {
        "key": "tools",
        "kind_field": "type",
        "strip_pattern": r"_\d{8}$",
        "client_types": ["function"],
        "untyped_client": True,
        "server": {"mcp": ["authorization_token"], "web_search": []},
    }


def test_omitted_fields_take_their_defaults() -> None:
    text = json.dumps({"version": 1, "endpoints": [{"method": "post", "path": "/x", "tools": {}}]})
    [endpoint] = ruleset_from_json(text).endpoints
    assert endpoint == Endpoint("POST", "/x", tools=ToolRules())
    assert endpoint.tools is not None
    assert endpoint.tools.client_types == {"function", "custom"}


def text_of(endpoint: dict[str, Any] | None = None, **top: Any) -> str:
    data: dict[str, Any] = {"version": 1, "endpoints": [endpoint] if endpoint else []}
    data.update(top)
    return json.dumps(data)


def endpoint(**fields: Any) -> dict[str, Any]:
    return {"method": "POST", "path": "/x", **fields}


E0 = r"ruleset.endpoints\[0\]"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{", "ruleset: not valid JSON"),
        (
            '{"version": 1, "version": 1, "endpoints": []}',
            "ruleset: not valid JSON: kernel/digest.py: json: the key .version. appears twice",
        ),
        ("[]", "ruleset: must be a JSON object"),
        (text_of(extra=1), r"ruleset: unknown keys \['extra'\]"),
        ('{"endpoints": []}', "ruleset.version: must be 1"),
        (text_of(version=2), "ruleset.version: must be 1"),
        (text_of(endpoints={}), "ruleset.endpoints: must be a list"),
        ('{"version": 1, "endpoints": [3]}', f"{E0}: must be a JSON object"),
        (text_of(endpoint(other=1)), rf"{E0}: unknown keys \['other'\]"),
        (text_of({"method": "GET"}), f"{E0}: needs exactly one of path or path_pattern"),
        (text_of(endpoint(path_pattern="/y")), f"{E0}: needs exactly one of path"),
        (text_of(endpoint(path="")), rf"{E0}.path: must be a non-empty string"),
        (text_of({"method": "GET", "path_pattern": "("}), rf"{E0}.path_pattern: invalid"),
        (text_of({"path": "/x"}), rf"{E0}.method: must be a non-empty string"),
        (text_of(endpoint(bodyless="yes")), rf"{E0}.bodyless: must be true or false"),
        (text_of(endpoint(body_keys="model")), rf"{E0}.body_keys: must be a list of strings"),
        (text_of(endpoint(body_keys=[1])), rf"{E0}.body_keys: must be a list of strings"),
        (text_of(endpoint(nested_keys=[])), rf"{E0}.nested_keys: must be a JSON object"),
        (text_of(endpoint(nested_keys={"": []})), rf"{E0}.nested_keys.: must be a non-empty"),
        (text_of(endpoint(nested_keys={"m": "id"})), rf"{E0}.nested_keys.m: must be a list"),
        (text_of(endpoint(betas=[None])), rf"{E0}.betas: must be a list of strings"),
        (text_of(endpoint(query_keys={})), rf"{E0}.query_keys: must be a list of strings"),
        (text_of(endpoint(tools=[])), rf"{E0}.tools: must be a JSON object"),
        (text_of(endpoint(tools={"x": 1})), rf"{E0}.tools: unknown keys \['x'\]"),
        (text_of(endpoint(tools={"key": ""})), rf"{E0}.tools.key: must be a non-empty"),
        (text_of(endpoint(tools={"kind_field": 1})), rf"{E0}.tools.kind_field: must be"),
        (text_of(endpoint(tools={"strip_pattern": ""})), rf"{E0}.tools.strip_pattern: must"),
        (text_of(endpoint(tools={"strip_pattern": "["})), rf"{E0}.tools.strip_pattern: invalid"),
        (text_of(endpoint(tools={"client_types": "function"})), rf"{E0}.tools.client_types"),
        (text_of(endpoint(tools={"untyped_client": 1})), rf"{E0}.tools.untyped_client: must"),
        (text_of(endpoint(tools={"server": []})), rf"{E0}.tools.server: must be a JSON object"),
        (text_of(endpoint(tools={"server": {"mcp": [2]}})), rf"{E0}.tools.server.mcp: must"),
    ],
)
def test_every_malformed_ruleset_names_where_it_is_wrong(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=r"^bridge/ruleset(_json)?.py: " + message):
        ruleset_from_json(text)


def test_duplicate_endpoints_are_refused_when_loaded() -> None:
    text = text_of(endpoint())[:-2] + ", " + json.dumps(endpoint()) + "]}"
    with pytest.raises(ValueError, match=r"endpoints\[1\]: duplicates an earlier entry"):
        ruleset_from_json(text)


@pytest.mark.parametrize(
    "broken",
    [
        endpoint(path=""),
        {"path": "/x"},
        {"method": "GET", "path_pattern": "("},
        endpoint(nested_keys={"": []}),
        endpoint(tools={"key": ""}),
        endpoint(tools={"strip_pattern": "["}),
        endpoint(tools={"server": {"": []}}),
    ],
)
def test_a_loading_error_names_the_loading_module(broken: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"^bridge/ruleset_json.py: ruleset.endpoints\[0\]"):
        ruleset_from_json(text_of(broken))
