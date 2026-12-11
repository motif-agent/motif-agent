import importlib
from pathlib import Path

import pytest

PACK = Path(__file__).parents[2].name
checks = importlib.import_module(f"motif.packs.{PACK}._shared.checks")


def test_a_count_is_an_int_that_is_not_a_bool() -> None:
    assert [checks.is_count(value) for value in (0, -3, True, 1.0)] == [True, True, False, False]


def test_a_required_count_is_at_least_its_floor() -> None:
    assert checks.require_count("m", "pages", 2, at_least=1) == 2
    for value in (0, True, "2"):
        with pytest.raises(ValueError, match=r"^m: pages: must be at least 1$"):
            checks.require_count("m", "pages", value, at_least=1)


def test_a_required_flag_is_a_bool() -> None:
    assert checks.require_flag("m", "strict", False) is False
    with pytest.raises(ValueError, match=r"^m: strict: must be True or False$"):
        checks.require_flag("m", "strict", 1)
