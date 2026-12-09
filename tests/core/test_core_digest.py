import json

import pytest

from motif.agent.core.digest import (
    MAX_JSON_DEPTH,
    MAX_OBJECT_STARTS,
    UnverifiableValue,
    json_object_in,
    json_value_of,
    snapshot_of,
    strict_json,
)


def test_a_non_string_key_is_refused_with_the_path_to_it() -> None:
    with pytest.raises(UnverifiableValue, match=r"value\.rows\[1\]\.cell: dict keys must be str"):
        snapshot_of({"rows": [{"a": 1}, {"cell": {2: "x"}}]})


def test_values_with_string_keys_only_are_snapshotted_canonically() -> None:
    assert snapshot_of({"b": [1, {"c": None}], "a": "x"}).content == b'{"a":"x","b":[1,{"c":null}]}'


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        ('{"a": NaN}', "NaN is not a JSON number"),
        ('{"a": -Infinity}', "-Infinity is not a JSON number"),
        ('{"a": 1, "a": 2}', "the key 'a' appears twice"),
        ('{"a": {"b": 1, "b": 1}}', "the key 'b' appears twice"),
        ("[" * 100_000 + "]" * 100_000, "nested deeper than 256"),
    ],
)
def test_json_value_of_refuses_values_a_reader_could_take_two_ways(
    content: str, problem: str
) -> None:
    with pytest.raises(UnverifiableValue, match=f"core/digest.py: json: {problem}"):
        json_value_of(content)


def test_json_value_of_still_reads_plain_json() -> None:
    assert json_value_of('{"a": [1, "x", null, true], "b": {"c": 0.5}}') == {
        "a": [1, "x", None, True],
        "b": {"c": 0.5},
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"x": 1}', {"x": 1}),
        ('Sure: {"x": 1} and more', {"x": 1}),
        ('```JSON\n{"x": 1}\n```', {"x": 1}),
        ('[{"x": 1}]', {"x": 1}),
        ('{broken {"x": 1}', {"x": 1}),
        ("[1, 2]", None),
        ("no object", None),
        ("{" * 100_000, None),
        ("{x} " * (MAX_OBJECT_STARTS + 1) + '{"x": 1}', None),
    ],
)
def test_json_object_in_finds_the_first_object_within_the_brace_limit(
    text: str, expected: dict[str, int] | None
) -> None:
    assert json_object_in(text) == expected


def test_strict_json_parses_plain_json() -> None:
    assert strict_json(b'{"a": [1, {"b": null}]}') == {"a": [1, {"b": None}]}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('{"a": 1, "a": 2}', "the key 'a' appears twice"),
        ('{"a": NaN}', "NaN is not a JSON number"),
        ("[Infinity]", "Infinity is not a JSON number"),
        ("[-Infinity]", "-Infinity is not a JSON number"),
        ("[" * 100_000 + "]" * 100_000, "nested deeper than 256"),
    ],
)
def test_strict_json_refuses_what_plain_json_would_accept(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        strict_json(text)


def test_strict_json_limits_depth_itself() -> None:
    deepest = "[" * MAX_JSON_DEPTH + "]" * MAX_JSON_DEPTH
    assert strict_json(deepest) is not None
    with pytest.raises(ValueError, match="nested deeper than 256"):
        strict_json("[" + deepest + "]")
    with pytest.raises(ValueError, match="nested deeper than 256"):
        strict_json(("[" + deepest + "]").encode())


def test_brackets_inside_strings_do_not_count_toward_depth() -> None:
    text = json.dumps({"a": "[" * 1000, "b": ['\\"{' * 500]})
    assert strict_json(text)["a"] == "[" * 1000
