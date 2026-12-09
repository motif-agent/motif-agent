import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE_CODES = frozenset({"PLR0917", "FBT001"})


def baseline() -> dict[str, list[str]]:
    lint = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["ruff"]["lint"]
    return {
        path: sorted(BASELINE_CODES & set(codes))
        for path, codes in lint["per-file-ignores"].items()
        if path.startswith("src/") and "*" not in path and BASELINE_CODES & set(codes)
    }


def test_every_core_file_in_the_ruff_baseline_still_needs_it() -> None:
    entries = baseline()
    assert entries
    stale = []
    for path, codes in sorted(entries.items()):
        found = subprocess.run(
            [
                sys.executable,
                "-m",
                "ruff",
                "check",
                "--isolated",
                "--select",
                ",".join(codes),
                "--config",
                "lint.pylint.max-positional-args=4",
                "--output-format",
                "concise",
                str(ROOT / path),
            ],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        stale += [f"{path}: {code}" for code in codes if f" {code} " not in found]
    assert stale == [], "remove these entries from pyproject.toml per-file-ignores"
