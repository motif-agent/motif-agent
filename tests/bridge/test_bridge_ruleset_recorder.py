from typing import Any

import pytest

from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.ruleset import Endpoint, Ruleset, ToolRules
from tystio.agent.bridge.ruleset_json import ruleset_from_json, ruleset_to_json
from tystio.agent.bridge.ruleset_recorder import Fact, RuleRecorder, SegmentRule


def described(
    body: Any = None,
    *,
    method: str = "post",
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


MESSAGE = {
    "model": "m",
    "metadata": {"user_id": "u"},
    "tools": [
        {"type": "function", "name": "f"},
        {"name": "untyped"},
        {"type": "web_search_20250305", "name": "web_search", "max_uses": 1},
        {"type": 7},
        "not a declaration",
    ],
}


def recorder(**options: Any) -> RuleRecorder:
    return RuleRecorder(allows_everything=True, **options)


def test_recording_needs_an_explicit_confirmation() -> None:
    with pytest.raises(ValueError, match=r"^bridge/ruleset_recorder.py: allows_everything: "):
        RuleRecorder(allows_everything=False)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"max_entries: must be at least 1"):
        recorder(max_entries=0)


def test_the_recorder_keeps_one_fact_per_permission_it_saw() -> None:
    record = recorder(strip_pattern=r"_\d{8}$")
    record(described(MESSAGE, betas=["files-api"], query=[["beta", "true"]]))
    record(described(MESSAGE))
    record(described(None, method="GET", path="/v1/models"))
    head = ("POST", "/v1/messages")
    assert set(record.snapshot()) == {
        Fact("path", *head),
        Fact("beta", *head, "files-api"),
        Fact("query_key", *head, "beta"),
        Fact("body_key", *head, "model"),
        Fact("body_key", *head, "metadata"),
        Fact("body_key", *head, "tools"),
        Fact("nested_object", *head, "metadata"),
        Fact("nested_key", *head, "metadata", "user_id"),
        Fact("client_tool", *head, "function"),
        Fact("untyped_tool", *head, ""),
        Fact("server_tool", *head, "web_search"),
        Fact("path", "GET", "/v1/models"),
        Fact("bodyless", "GET", "/v1/models"),
    }
    assert record.snapshot() == tuple(sorted(record.snapshot()))


def test_a_non_object_body_or_tools_value_records_only_what_it_can() -> None:
    record = recorder()
    record(described([1, 2]))
    record(described({"tools": "none"}, path="/v1/other"))
    assert record.snapshot() == (
        Fact("body_key", "POST", "/v1/other", "tools"),
        Fact("path", "POST", "/v1/messages"),
        Fact("path", "POST", "/v1/other"),
    )


def test_the_recorder_stops_at_max_entries_without_keeping_the_overflow() -> None:
    record = recorder(max_entries=3)
    record(described({"a": 1}))
    record(described({"a": 2}))
    with pytest.raises(RequestRefused, match=r"more than 3 distinct facts; raise max_entries"):
        record(described({"b": 1, "c": 1}))
    assert record.snapshot() == (
        Fact("body_key", "POST", "/v1/messages", "a"),
        Fact("path", "POST", "/v1/messages"),
    )


def test_the_fields_of_a_tool_declaration_take_no_entries() -> None:
    record = recorder(max_entries=3)
    tool = {"type": "function", "name": "f", "description": "d", "input_schema": {}}
    record(described({"tools": [tool]}))
    assert len(record.snapshot()) == 3


def test_an_overlong_name_is_refused() -> None:
    record = recorder()
    with pytest.raises(RequestRefused, match="name is longer than 256 characters"):
        record(described({"k" * 257: 1}))
    record(described({"k" * 256: 1}))


def test_an_exported_ruleset_allows_what_was_recorded_and_nothing_more() -> None:
    record = recorder(strip_pattern=r"_\d{8}$")
    seen = [
        described(MESSAGE, betas=["files-api"], query=[["beta", "true"]]),
        described(None, method="GET", path="/v1/models"),
    ]
    for request in seen:
        record(request)
    ruleset = record.export()
    messages, models = (
        next(found for found in ruleset.endpoints if found.path == path)
        for path in ("/v1/messages", "/v1/models")
    )
    assert models == Endpoint("GET", "/v1/models", bodyless=True)
    assert messages.body_keys == {"model", "metadata", "tools"}
    assert messages.nested_keys == {"metadata": {"user_id"}}
    assert messages.betas == {"files-api"}
    assert messages.query_keys == {"beta"}
    assert messages.tools == ToolRules(
        strip_pattern=r"_\d{8}$",
        client_types={"function"},
        untyped_client=True,
        server={"web_search": frozenset()},
    )
    valid_tools = [
        tool for tool in MESSAGE["tools"] if isinstance(tool, dict) and tool.get("type") != 7
    ]
    ruleset.check(described({**MESSAGE, "tools": valid_tools}, betas=["files-api"]))
    ruleset.check(described(None, method="GET", path="/v1/models"))
    with pytest.raises(RequestRefused, match=r"\['system'\] are not allowed"):
        ruleset.check(described({"system": "s"}))
    with pytest.raises(RequestRefused, match="server tool 'bash' is not allowed"):
        ruleset.check(described({"tools": [{"type": "bash_20250124"}]}))
    with pytest.raises(RequestRefused, match="path: GET /v1/files is not allowed"):
        ruleset.check(described(None, method="GET", path="/v1/files"))


def test_export_generalizes_paths_by_whole_pattern_or_segment() -> None:
    record = recorder()
    for path in (
        "/v1/files/file_1",
        "/v1/files/file_2",
        "/v1/models/a.b",
        "/v1/batches/b1/results",
    ):
        record(described(None, method="GET", path=path))
    record(described({"tools": [{"type": "custom"}]}, path="/v1/files/file_3"))
    ruleset = record.export(
        [r"/v1/batches/[^/]+/results", SegmentRule(find=r"file_\d+", replace_with=r"file_\d+")]
    )
    labels = sorted(endpoint.label for endpoint in ruleset.endpoints)
    assert labels == [
        r"GET /v1/models/a.b",
        r"GET ~/v1/batches/[^/]+/results",
        r"GET ~/v1/files/file_\d+",
        r"POST ~/v1/files/file_\d+",
    ]
    files = next(found for found in ruleset.endpoints if found.label == r"GET ~/v1/files/file_\d+")
    assert files.bodyless and files.pattern
    ruleset.check(described(None, method="GET", path="/v1/files/file_99"))
    ruleset.check(described(None, method="GET", path="/v1/batches/b9/results"))
    ruleset.check(described({"tools": [{"type": "custom"}]}, path="/v1/files/file_4"))
    with pytest.raises(RequestRefused, match="path: GET /v1/models/aXb is not allowed"):
        ruleset.check(described(None, method="GET", path="/v1/models/aXb"))


def test_endpoints_merged_by_generalization_keep_every_permission() -> None:
    record = recorder()
    record(
        described(
            {"meta": {"a": 1}, "tools": [{"type": "function"}]},
            path="/v1/x/1",
            betas=["b1"],
            query=[["q", "1"]],
        )
    )
    record(
        described(
            {"meta": {"b": 1}, "tools": [{"name": "untyped"}, {"type": "mcp"}]}, path="/v1/x/2"
        )
    )
    record(described(None, path="/v1/x/3"))
    [merged] = record.export([SegmentRule(find=r"\d+", replace_with=r"\d+")]).endpoints
    assert merged.identity == ("POST", True, r"/v1/x/\d+")
    assert merged.bodyless
    assert merged.body_keys == {"meta", "tools"}
    assert merged.nested_keys == {"meta": {"a", "b"}}
    assert merged.betas == {"b1"}
    assert merged.query_keys == {"q"}
    assert merged.tools == ToolRules(
        client_types={"function"}, untyped_client=True, server={"mcp": frozenset()}
    )


@pytest.mark.parametrize(
    "rule",
    ["(", SegmentRule(find="(", replace_with="x"), SegmentRule(find="x", replace_with="(")],
    ids=["whole", "segment_find", "segment_replacement"],
)
def test_an_invalid_generalization_is_a_value_error(rule: Any) -> None:
    record = recorder()
    record(described({}))
    with pytest.raises(ValueError, match=r"^bridge/ruleset.py: generalize: invalid regular"):
        record.export([rule])


def test_an_empty_recorder_exports_an_empty_ruleset() -> None:
    assert recorder().export() == Ruleset(())


def test_an_export_allows_a_field_seen_both_as_text_and_as_an_object() -> None:
    record = recorder()
    first = described({"tool_choice": {"type": "function", "function": {"name": "f"}}})
    second = described({"tool_choice": "auto"})
    record(first)
    record(second)
    ruleset = record.export()
    ruleset.check(first)
    ruleset.check(second)


@pytest.mark.parametrize("recorded", [[], [{"type": 7}], None])
def test_an_export_that_saw_no_usable_tool_allows_no_tool(recorded: Any) -> None:
    record = recorder()
    record(described({"model": "m", "tools": recorded}))
    ruleset = record.export()
    assert ruleset.endpoints[0].tools == ToolRules(client_types=frozenset())
    ruleset.check(described({"model": "m", "tools": []}))
    ruleset.check(described({"model": "m"}))
    with pytest.raises(RequestRefused, match="server tool 'bash_20250124' is not allowed"):
        ruleset.check(described({"tools": [{"type": "bash_20250124", "name": "bash"}]}))
    with pytest.raises(RequestRefused, match="server tool 'function' is not allowed"):
        ruleset.check(described({"tools": [{"type": "function", "name": "f"}]}))
    with pytest.raises(RequestRefused, match="tools: must be a JSON array"):
        ruleset.check(described({"tools": "anything"}))


def test_an_export_without_a_tools_field_keeps_no_tool_rules() -> None:
    record = recorder()
    record(described({"model": "m"}))
    assert record.export().endpoints[0].tools is None


@pytest.mark.parametrize(
    ("body", "options", "kind"),
    [
        ({"tools": [{"type": ""}]}, {}, "server_tool"),
        ({"tools": [{"type": "_20250101"}]}, {"strip_pattern": r"_\d{8}$"}, "server_tool"),
        ({"": {"a": 1}}, {}, "nested_key"),
        ({"": {}}, {}, "nested_object"),
    ],
)
def test_a_name_that_a_ruleset_file_cannot_hold_is_refused(
    body: Any, options: dict[str, Any], kind: str
) -> None:
    record = recorder(**options)
    message = rf"^bridge/ruleset_recorder.py: recorder: {kind}: an empty name cannot be written"
    with pytest.raises(RequestRefused, match=message):
        record(described(body))
    assert record.snapshot() == ()


def test_an_object_that_was_always_empty_allows_no_nested_field() -> None:
    record = recorder()
    record(described({"model": "m", "metadata": {}}))
    ruleset = record.export()
    assert ruleset.endpoints[0].nested_keys == {"metadata": frozenset()}
    loaded = ruleset_from_json(ruleset_to_json(ruleset))
    assert loaded == ruleset
    for checked in (ruleset, loaded):
        checked.check(described({"model": "m", "metadata": {}}))
        checked.check(described({"model": "m"}))
        with pytest.raises(RequestRefused, match=r"body.metadata: \['exfil'\] are not allowed"):
            checked.check(described({"model": "m", "metadata": {"exfil": "s"}}))


def test_an_export_can_be_written_and_loaded_again() -> None:
    record = recorder(strip_pattern=r"_\d{8}$")
    record(described(MESSAGE, betas=["files-api"], query=[["", "x"]]))
    record(described({"": 1, "tools": [], "empty": {}}, path="/v1/other"))
    ruleset = record.export()
    assert ruleset_from_json(ruleset_to_json(ruleset)) == ruleset
