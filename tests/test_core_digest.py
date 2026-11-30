import pytest

from motif.agent.core.digest import UnverifiableValue, snapshot_of


def test_a_non_string_key_is_refused_with_the_path_to_it() -> None:
    with pytest.raises(UnverifiableValue, match=r"value\.rows\[1\]\.cell: dict keys must be str"):
        snapshot_of({"rows": [{"a": 1}, {"cell": {2: "x"}}]})


def test_values_with_string_keys_only_are_snapshotted_canonically() -> None:
    assert snapshot_of({"b": [1, {"c": None}], "a": "x"}).content == b'{"a":"x","b":[1,{"c":null}]}'
