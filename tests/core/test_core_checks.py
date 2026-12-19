import pytest

from tystio.agent.kernel.checks import is_count, require_count, require_flag, require_text


@pytest.mark.parametrize("value", [0, 1, 10**6])
def test_whole_numbers_are_counts(value: int) -> None:
    assert is_count(value)
    assert require_count("m.py", "limit", value) == value


@pytest.mark.parametrize("value", [True, False, 1.0, "3", None])
def test_bools_floats_text_and_none_are_not_counts(value: object) -> None:
    assert not is_count(value)
    with pytest.raises(ValueError, match="^m.py: limit: must be at least 1$"):
        require_count("m.py", "limit", value, at_least=1)


def test_a_count_below_the_floor_is_refused() -> None:
    assert require_count("m.py", "size", 2, at_least=2) == 2
    with pytest.raises(ValueError, match="^m.py: size: must be at least 2$"):
        require_count("m.py", "size", 1, at_least=2)


def test_text_and_flags_are_checked_by_type() -> None:
    assert require_text("m.py", "name", "x") == "x"
    assert require_flag("m.py", "strict", False) is False
    with pytest.raises(ValueError, match="^m.py: name: must be a string$"):
        require_text("m.py", "name", 1)
    with pytest.raises(ValueError, match="^m.py: strict: must be True or False$"):
        require_flag("m.py", "strict", 1)


def test_a_bool_limit_is_refused_where_it_used_to_count_as_one() -> None:
    from datetime import UTC, datetime, timedelta

    from tystio.agent.ext.replay.recording import RecordVault

    with pytest.raises(ValueError, match="max_recordings: must be at least 1"):
        RecordVault(
            lambda: datetime.now(UTC), timedelta(hours=1), frozenset({"r"}), max_recordings=True
        )
