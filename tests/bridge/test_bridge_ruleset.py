from typing import Any

import pytest

from motif.agent.bridge.contract import RequestRefused
from motif.agent.bridge.rules import (
    allowed,
    check_fields,
    check_query,
    check_server_tools,
    checked_body,
    refusal,
    require_fields,
)
from motif.agent.bridge.ruleset import (
    Endpoint,
    Ruleset,
    RulesetDiff,
    ToolRules,
    ruleset_inspector,
)

M = "test/module.py"


def described(
    body: Any = None,
    *,
    method: str = "POST",
    path: str = "/v1/messages",
    betas: list[str] | None = None,
    query: list[list[str]] | None = None,
) -> dict[str, Any]:
    return {
        "token": "t",
        "method": method,
        "path": path,
        "betas": betas or [],
        "body": body,
        "query": query or [],
    }


def test_a_refusal_names_module_target_and_reason() -> None:
    error = refusal(M, "body", "bad")
    assert isinstance(error, RequestRefused)
    assert str(error) == "test/module.py: body: bad"


def test_require_fields_lists_only_the_missing_or_empty_fields() -> None:
    check = require_fields("b", "a", "c")
    check({"type": "mcp", "a": "x", "b": "y", "c": "z"})
    with pytest.raises(
        RequestRefused, match=r"^bridge/rules.py: tools: 'mcp' needs \['a', 'c'\] to be allowed$"
    ):
        check({"type": "mcp", "b": "y", "c": ""})


def test_allowed_accepts_any_declaration() -> None:
    assert allowed()({"type": "anything"}) is None


def test_check_query_refuses_undeclared_parameters() -> None:
    check_query(M, {"query": [["beta", "true"]]}, frozenset({"beta"}))
    check_query(M, {})
    check_query(M, {"query": None})
    with pytest.raises(RequestRefused, match=r"^test/module.py: query: \['a', 'z'\] are not"):
        check_query(M, {"query": [["z", "1"], ["a", "2"], ["beta", "x"]]}, frozenset({"beta"}))


def test_checked_body_checks_path_query_and_object_shape() -> None:
    body = checked_body(M, described({"a": 1}), lambda path: path == "/v1/messages")
    assert body == {"a": 1}
    with pytest.raises(RequestRefused, match=r"^test/module.py: path: POST /v1/other is not"):
        checked_body(M, described({}, path="/v1/other"), lambda path: False)
    with pytest.raises(RequestRefused, match=r"^test/module.py: query: "):
        checked_body(M, described({}, query=[["q", "1"]]), lambda path: True)
    checked_body(
        M, described({}, query=[["q", "1"]]), lambda path: True, query_keys=frozenset({"q"})
    )
    not_objects: list[Any] = [None, [], "x", 1]
    for not_object in not_objects:
        with pytest.raises(RequestRefused, match=r"^test/module.py: body: must be a JSON object"):
            checked_body(M, described(not_object), lambda path: True)


def test_check_fields_names_the_unknown_fields_sorted() -> None:
    check_fields(M, {"a": 1}, frozenset({"a", "b"}))
    with pytest.raises(RequestRefused, match=r"\['x', 'y'\] are not allowed request fields"):
        check_fields(M, {"y": 1, "a": 1, "x": 2}, frozenset({"a"}))


def test_check_server_tools_runs_the_named_check_and_refuses_the_unnamed() -> None:
    seen: list[str] = []
    checks = {"web_search": lambda declaration: seen.append(declaration["type"])}
    check_server_tools(M, [("web_search", {"type": "web_search_1"})], checks)
    assert seen == ["web_search_1"]
    with pytest.raises(RequestRefused, match=r"^test/module.py: tools: server tool 'bash' is not"):
        check_server_tools(M, [("bash", {})], checks)


def test_an_endpoint_normalizes_its_method_and_sets() -> None:
    endpoint = Endpoint(
        "post",
        "/v1/messages",
        body_keys=frozenset({"model"}),
        nested_keys={"metadata": {"user_id"}},
        betas={"b"},
        query_keys={"q"},
    )
    assert endpoint.method == "POST"
    assert endpoint.identity == ("POST", False, "/v1/messages")
    assert endpoint.label == "POST /v1/messages"
    assert endpoint.nested_keys == {"metadata": frozenset({"user_id"})}
    assert isinstance(endpoint.betas, frozenset)
    assert isinstance(endpoint.query_keys, frozenset)
    assert Endpoint("GET", r"/v1/files/[^/]+", pattern=True).label == r"GET ~/v1/files/[^/]+"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"method": "", "path": "/x"}, "method: must be a non-empty string"),
        ({"method": "GET", "path": ""}, "path: must be a non-empty string"),
        ({"method": "GET", "path": "v1/x"}, "path: 'v1/x' must start with '/'"),
        ({"method": "GET", "path": "(", "pattern": True}, "path_pattern: invalid regular"),
    ],
)
def test_an_endpoint_validates_its_shape(arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=r"^bridge/ruleset.py: " + message):
        Endpoint(**arguments)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"key": ""}, "key: must be"),
        ({"kind_field": ""}, "kind_field: must be"),
        ({"strip_pattern": "["}, "strip_pattern: invalid regular expression"),
    ],
)
def test_tool_rules_validate_their_shape(arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=r"^bridge/ruleset.py: " + message):
        ToolRules(**arguments)


def test_an_endpoint_matches_method_and_literal_or_pattern_path() -> None:
    literal = Endpoint("GET", "/v1/models")
    assert literal.matches("get", "/v1/models")
    assert not literal.matches("POST", "/v1/models")
    assert not literal.matches("GET", "/v1/models/x")
    pattern = Endpoint("GET", r"/v1/models/[a-z-]+", pattern=True)
    assert pattern.matches("GET", "/v1/models/claude-x")
    assert not pattern.matches("GET", "/v1/models/claude-x/extra")
    assert not pattern.matches("GET", "/prefix/v1/models/claude")


def test_tool_classification() -> None:
    rules = ToolRules(strip_pattern=r"_\d{8}$")
    assert rules.classify({"type": "function"}) == ("client", "function")
    assert rules.classify({"type": "custom"}) == ("client", "custom")
    assert rules.classify({"name": "x"}) == ("untyped", "")
    assert rules.classify({"type": "web_search_20250305"}) == ("server", "web_search")
    assert rules.classify({"type": "bash"}) == ("server", "bash")
    assert rules.classify({"type": 3}) is None
    assert rules.classify("function") is None
    assert ToolRules().classify({"type": "web_search_20250305"}) == (
        "server",
        "web_search_20250305",
    )
    assert ToolRules(kind_field="kind").classify({"kind": "function", "type": "x"}) == (
        "client",
        "function",
    )


MESSAGES = Endpoint(
    "POST",
    "/v1/messages",
    body_keys=frozenset({"model", "messages", "tools", "metadata", "mcp_servers"}),
    nested_keys={"metadata": {"user_id"}},
    betas={"files-api"},
    query_keys={"beta"},
    tools=ToolRules(
        strip_pattern=r"_\d{8}$", server={"web_search": set(), "mcp": {"authorization_token"}}
    ),
)


def test_a_body_within_the_endpoint_rules_passes() -> None:
    body = {
        "model": "m",
        "messages": [],
        "metadata": {"user_id": "u"},
        "tools": [
            {"type": "function", "name": "f"},
            {"type": "web_search_20250305", "name": "web_search"},
            {"type": "mcp_20250101", "authorization_token": "t"},
        ],
    }
    Ruleset((MESSAGES,)).check(described(body, betas=["files-api"], query=[["beta", "1"]]))


@pytest.mark.parametrize(
    ("body", "extra", "message"),
    [
        ({"model": "m"}, {"betas": ["other"]}, r"betas: \['other'\] are not allowed"),
        ({"model": "m"}, {"query": [["x", "1"]]}, r"query: \['x'\] are not allowed"),
        ({"model": "m", "system": "s"}, {}, r"body: \['system'\] are not allowed request"),
        ({"metadata": "u"}, {}, r"body.metadata: must be a JSON object"),
        ({"metadata": {"ip": "1"}}, {}, r"body.metadata: \['ip'\] are not allowed fields"),
        ({"tools": {}}, {}, r"tools: must be a JSON array"),
        ({"tools": ["x"]}, {}, r"tools: declarations must be JSON objects whose 'type'"),
        ({"tools": [{"type": None}]}, {}, r"tools: declaration without 'type' is not allowed"),
        ({"tools": [{"type": "bash_20250124"}]}, {}, r"tools: server tool 'bash' is not"),
        ({"tools": [{"type": "mcp_20250101"}]}, {}, r"'mcp_20250101' needs \['authorization"),
    ],
)
def test_a_body_outside_the_endpoint_rules_is_refused(
    body: dict[str, Any], extra: dict[str, Any], message: str
) -> None:
    with pytest.raises(RequestRefused, match=message):
        Ruleset((MESSAGES,)).check({**described(body), **extra})


def test_an_untyped_tool_can_be_declared_a_client_tool() -> None:
    endpoint = Endpoint(
        "POST", "/v1/chat", body_keys=frozenset({"tools"}), tools=ToolRules(untyped_client=True)
    )
    ruleset_inspector(Ruleset((endpoint,)))(described({"tools": [{"name": "x"}]}, path="/v1/chat"))


def test_a_tools_body_key_without_tool_rules_refuses_every_server_tool() -> None:
    endpoint = Endpoint("POST", "/v1/chat", body_keys=frozenset({"tools"}))
    check = ruleset_inspector(Ruleset((endpoint,)))
    check(described({"tools": [{"name": "x"}, {"type": "function"}]}, path="/v1/chat"))
    with pytest.raises(RequestRefused, match=r"tools: server tool 'web_search_20250305' is not"):
        check(described({"tools": [{"type": "web_search_20250305"}]}, path="/v1/chat"))
    with pytest.raises(RequestRefused, match=r"tools: must be a JSON array"):
        check(described({"tools": "all"}, path="/v1/chat"))


def test_a_bodyless_endpoint_accepts_a_request_without_a_body() -> None:
    ruleset = Ruleset(
        (
            Endpoint("GET", "/v1/models", bodyless=True, query_keys={"limit"}),
            Endpoint("GET", r"/v1/models/[^/]+", pattern=True, bodyless=True),
        )
    )
    ruleset.check(described(method="GET", path="/v1/models", query=[["limit", "1"]]))
    ruleset.check(described(method="GET", path="/v1/models/claude"))
    with pytest.raises(RequestRefused, match=r"query: \['after'\] are not allowed"):
        ruleset.check(described(method="GET", path="/v1/models", query=[["after", "x"]]))
    with pytest.raises(RequestRefused, match=r"body: \['x'\] are not allowed request"):
        ruleset.check(described({"x": 1}, method="GET", path="/v1/models"))


def test_an_endpoint_that_needs_a_body_refuses_a_request_without_one() -> None:
    with pytest.raises(RequestRefused, match=r"^bridge/ruleset.py: body: must be a JSON object"):
        Ruleset((MESSAGES,)).check(described(None))


def test_an_unknown_path_or_method_is_refused() -> None:
    ruleset = Ruleset((MESSAGES,))
    with pytest.raises(RequestRefused, match=r"^bridge/ruleset.py: path: POST /v1/files is not"):
        ruleset.check(described({}, path="/v1/files"))
    with pytest.raises(RequestRefused, match=r"path: GET /v1/messages is not allowed"):
        ruleset.check(described({}, method="GET"))


def test_any_matching_endpoint_may_accept_the_request() -> None:
    ruleset = Ruleset(
        (
            Endpoint("POST", "/v1/x", body_keys=frozenset({"a"})),
            Endpoint("POST", r"/v1/.+", pattern=True, body_keys=frozenset({"b"})),
        )
    )
    ruleset.check(described({"a": 1}, path="/v1/x"))
    ruleset.check(described({"b": 1}, path="/v1/x"))
    with pytest.raises(RequestRefused, match=r"\['c'\] are not allowed"):
        ruleset.check(described({"c": 1}, path="/v1/x"))


def test_a_query_key_declared_by_any_matching_endpoint_reaches_the_endpoint_check() -> None:
    ruleset = Ruleset(
        (
            Endpoint("POST", "/v1/x", body_keys=frozenset({"a"})),
            Endpoint("POST", r"/v1/.+", pattern=True, body_keys=frozenset({"a"}), query_keys={"q"}),
        )
    )
    ruleset.check(described({"a": 1}, path="/v1/x", query=[["q", "1"]]))


def test_a_description_without_betas_is_checked() -> None:
    plain = {key: value for key, value in described({"model": "m"}).items() if key != "betas"}
    Ruleset((MESSAGES,)).check(plain)


def test_endpoints_are_sorted_and_duplicates_refused() -> None:
    b, a = Endpoint("POST", "/b"), Endpoint("GET", "/a")
    assert Ruleset((b, a)).endpoints == (a, b)
    with pytest.raises(ValueError, match=r"^bridge/ruleset.py: endpoints\[1\]: duplicates"):
        Ruleset((Endpoint("get", "/a"), Endpoint("GET", "/a")))
    Ruleset((Endpoint("GET", "/a"), Endpoint("GET", "/a", pattern=True)))


def test_facts_list_every_permission() -> None:
    endpoint = Endpoint(
        "GET",
        r"/v1/m/.+",
        pattern=True,
        bodyless=True,
        body_keys=frozenset({"tools", "meta"}),
        nested_keys={"meta": {"id"}},
        betas={"b1"},
        query_keys={"q"},
        tools=ToolRules(client_types={"function"}, server={"mcp": {"token"}}),
    )
    head = r"GET ~/v1/m/.+"
    assert endpoint.facts() == {
        f"path: {head}",
        f"bodyless: {head}",
        f"body_key: {head}: tools",
        f"body_key: {head}: meta",
        f"nested_object: {head}: meta",
        f"nested_key: {head}: meta.id",
        f"beta: {head}: b1",
        f"query_key: {head}: q",
        f"tool config: {head}: key=tools kind_field=type strip=None untyped_client=False",
        f"tool client_type: {head}: function",
        f"tool server: {head}: mcp",
        f"tool required: {head}: mcp.token",
    }


def test_a_diff_shows_what_a_new_ruleset_adds_and_removes() -> None:
    before = Ruleset((Endpoint("POST", "/v1/x", body_keys=frozenset({"a", "b"})),))
    after = Ruleset(
        (
            Endpoint("POST", "/v1/x", body_keys=frozenset({"a", "c"})),
            Endpoint("GET", "/v1/y", bodyless=True),
        )
    )
    diff = before.diff(after)
    assert diff == RulesetDiff(
        added=(
            "body_key: POST /v1/x: c",
            "bodyless: GET /v1/y",
            "path: GET /v1/y",
        ),
        removed=("body_key: POST /v1/x: b",),
    )
    assert not diff.empty
    assert before.diff(before).empty
    assert Ruleset(()).facts() == frozenset()
