from types import SimpleNamespace
from typing import Any, cast

import bench_verification
import bench_verification_extended


def measured(name: str, *, wrong_releases: int = 0, wrong_blocks: int = 0) -> Any:
    return SimpleNamespace(name=name, wrong_releases=wrong_releases, wrong_blocks=wrong_blocks)


def test_a_wrong_release_or_block_fails_the_benchmark() -> None:
    results = [
        measured("fine"),
        measured("leaky", wrong_releases=1),
        measured("stuck", wrong_blocks=2),
    ]
    assert bench_verification.failures(cast(Any, results)) == ["leaky", "stuck"]


def test_work_left_behind_fails_the_extended_benchmark() -> None:
    results: list[dict[str, Any]] = [
        {"scenario": "fine", "wrong_releases": 0, "leftover_tasks": 0},
        {"scenario": "leaky", "wrong_releases": 1},
        {"scenario": "stuck", "slots_in_flight_after": 3},
        {"scenario": "timing", "p50_ms": 9000.0},
    ]
    assert bench_verification_extended.failures(results) == ["leaky", "stuck"]


async def test_the_rate_limited_scenario_counts_flagged_answers_it_released(
    monkeypatch: Any,
) -> None:
    async def passes_everything(self: Any, content: bytes, operation: Any) -> bytes:
        return b'{"ok": true}'

    monkeypatch.setattr(bench_verification_extended.Provider, "__call__", passes_everything)
    measured = await bench_verification_extended.rate_limited("probe", 32, quick=True)
    assert measured["wrong_releases"] == 32
    assert bench_verification_extended.failures([measured]) == ["probe"]
