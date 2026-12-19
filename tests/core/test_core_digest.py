import json
from typing import Any

import pytest

from tystio.agent.kernel.digest import (
    MAX_JSON_DEPTH,
    MAX_OBJECT_STARTS,
    JsonRefused,
    Snapshot,
    UnverifiableValue,
    canonical_json,
    digest_of_bytes,
    exact_json,
    json_copy,
    json_object_in,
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
def test_exact_json_refuses_values_a_reader_could_take_two_ways(content: str, problem: str) -> None:
    with pytest.raises(UnverifiableValue, match=f"kernel/digest.py: json: {problem}"):
        exact_json(content)


@pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe[]", "", "[1,]"])
def test_exact_json_refuses_malformed_content_as_unverifiable(content: bytes | str) -> None:
    with pytest.raises(UnverifiableValue, match=r"^kernel/digest.py: exact_json: not UTF-8 JSON: "):
        exact_json(content)


@pytest.mark.parametrize(
    ("value", "path"),
    [
        ({1: "a"}, r"value: dict keys must be str, got int"),
        ({1: "a", "1": "b"}, r"value: dict keys must be str, got int"),
        ([{"x": {None: 1}}], r"value\[0\]\.x: dict keys must be str, got NoneType"),
        ({(1, 2): "a"}, r"value: dict keys must be str, got tuple"),
    ],
)
def test_json_copy_refuses_keys_that_are_not_strings(value: Any, path: str) -> None:
    with pytest.raises(UnverifiableValue, match=f"^kernel/digest.py: {path}$"):
        json_copy(value)


def test_json_copy_refuses_a_value_nested_deeper_than_strict_json_reads() -> None:
    deep: Any = []
    for _ in range(MAX_JSON_DEPTH):
        deep = [deep]
    with pytest.raises(UnverifiableValue, match=f"nested deeper than {MAX_JSON_DEPTH}"):
        json_copy(deep)
    assert json_copy({"a": (1, "x"), "b": None}) == {"a": [1, "x"], "b": None}


def test_exact_json_still_reads_plain_json() -> None:
    assert exact_json('{"a": [1, "x", null, true], "b": {"c": 0.5}}') == {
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


def test_many_shallow_brackets_are_not_counted_as_depth() -> None:
    siblings = "[" + ",".join(["[]"] * 300) + "]"
    assert len(strict_json(siblings)) == 300
    deepest_with_siblings = "[" * MAX_JSON_DEPTH + "]" * MAX_JSON_DEPTH
    text = "[" + ",".join(["{}"] * 300) + "," + deepest_with_siblings[1:-1] + "]"
    assert len(strict_json(text)) == 301
    with pytest.raises(ValueError, match="nested deeper than 256"):
        strict_json("[" + ",".join(["{}"] * 300) + "," + deepest_with_siblings + "]")


def test_a_float_literal_that_would_change_names_its_digit_count() -> None:
    with pytest.raises(
        UnverifiableValue,
        match=(
            r"^kernel/digest.py: exact_json: a number literal with 20 digits cannot be held "
            r"exactly as a float, so decoding it would silently change the value; send the "
            r"amount as a string \(for example a Decimal rendered with str\) instead$"
        ),
    ):
        exact_json('{"amount": 1234567890.1234567890e3}')


def test_canonical_json_keeps_non_ascii_text_and_refuses_nan() -> None:
    assert canonical_json({"이름": "값"}) == '{"이름":"값"}'
    with pytest.raises(ValueError, match="not JSON compliant"):
        canonical_json({"amount": float("nan")})
    with pytest.raises(ValueError, match="not JSON compliant"):
        json_copy({"amount": float("inf")})


def test_an_upper_case_exponent_is_counted_like_a_lower_case_one() -> None:
    with pytest.raises(UnverifiableValue, match=r"a number literal with 20 digits"):
        exact_json('{"amount": 1234567890.1234567890E3}')


def test_a_snapshot_refuses_what_strict_json_could_not_read_back() -> None:
    deepest: Any = []
    for _ in range(MAX_JSON_DEPTH - 1):
        deepest = [deepest]
    assert strict_json(snapshot_of(deepest).content) == deepest
    with pytest.raises(UnverifiableValue, match="value: nested deeper than 256"):
        snapshot_of({"x": deepest})
    tall: Any = {}
    for _ in range(5000):
        tall = {"a": tall}
    with pytest.raises(UnverifiableValue, match="nested deeper than 256"):
        snapshot_of(tall)


def test_a_snapshot_is_built_only_from_content_and_its_own_digest() -> None:
    content = b'{"a":[1,null]}'
    assert Snapshot(content, digest_of_bytes(content)).value == {"a": [1, None]}
    with pytest.raises(
        UnverifiableValue, match=r"^kernel/digest.py: snapshot: digest does not match content$"
    ):
        Snapshot(content, digest_of_bytes(b"{}"))


def test_a_repeated_key_is_refused_with_the_whole_reason() -> None:
    with pytest.raises(
        JsonRefused,
        match=(
            r"^kernel/digest.py: json: the key 'a' appears twice, so the value depends on "
            r"which copy a reader keeps; send each key once$"
        ),
    ):
        strict_json('{"a": 1, "a": 2}')


def test_objects_alone_count_toward_depth() -> None:
    deep = '{"a":' * (MAX_JSON_DEPTH + 1) + "1" + "}" * (MAX_JSON_DEPTH + 1)
    with pytest.raises(JsonRefused, match="nested deeper than 256"):
        strict_json(deep)


def test_closing_a_bracket_lowers_the_depth_by_one_level_only() -> None:
    opened = MAX_JSON_DEPTH - 56
    text = "[" * opened + "[]," + "[" * 100 + "]" * 100 + "]" * opened
    with pytest.raises(JsonRefused, match="nested deeper than 256"):
        strict_json(text)


def test_a_recursion_error_while_reading_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def recursing(*_: object, **__: object) -> object:
        raise RecursionError

    monkeypatch.setattr(json, "loads", recursing)
    with pytest.raises(JsonRefused, match=r"^kernel/digest.py: json: nested too deeply$"):
        strict_json("[]")


def test_an_exponent_too_large_for_a_decimal_is_refused_as_inexact() -> None:
    with pytest.raises(UnverifiableValue, match=r"a number literal with 1 digits"):
        exact_json("[1e" + "9" * 30 + "]")


def test_json_object_in_tries_the_very_next_brace() -> None:
    assert json_object_in('{{"x": 1}') == {"x": 1}


def test_a_value_json_cannot_write_is_refused_with_the_reason() -> None:
    with pytest.raises(
        UnverifiableValue,
        match=r"^kernel/digest.py: value: Object of type set is not JSON serializable$",
    ):
        snapshot_of({"a": {1}})
