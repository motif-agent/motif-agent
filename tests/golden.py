import os
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "golden"
UPDATE = "TYSTIO_UPDATE_GOLDEN"


def assert_golden(name: str, text: str) -> None:
    """``text`` equals tests/golden/<name>; ``TYSTIO_UPDATE_GOLDEN=1`` rewrites the file instead."""
    path = GOLDEN / name
    if os.environ.get(UPDATE) == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return
    assert path.is_file(), f"no golden file {name}; record it with {UPDATE}=1"
    assert text == path.read_text(encoding="utf-8"), f"{name} changed; review and set {UPDATE}=1"
