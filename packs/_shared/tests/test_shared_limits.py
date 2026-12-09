import importlib
from pathlib import Path

import pytest

PACK = Path(__file__).parents[2].name
limits = importlib.import_module(f"motif.packs.{PACK}._shared.limits")


def test_a_value_is_read_up_to_its_limit() -> None:
    assert limits.value_text("m", "text", "x" * limits.MAX_VALUE_LENGTH) == "x" * 256
    with pytest.raises(ValueError, match=r"^m: text: longer than 256 characters$"):
        limits.value_text("m", "text", "x" * 257)


def test_running_text_is_scanned_up_to_its_limit() -> None:
    assert limits.running_text("m", "text", "x" * limits.MAX_TEXT_LENGTH)
    with pytest.raises(ValueError, match=r"^m: text: longer than 1000000 characters$"):
        limits.running_text("m", "text", "x" * (limits.MAX_TEXT_LENGTH + 1))


@pytest.mark.parametrize("check", ["value_text", "running_text"])
def test_a_value_must_be_a_string(check: str) -> None:
    with pytest.raises(ValueError, match=r"^m: text: must be a string$"):
        getattr(limits, check)("m", "text", 5)
