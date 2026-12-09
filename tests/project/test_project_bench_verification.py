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
