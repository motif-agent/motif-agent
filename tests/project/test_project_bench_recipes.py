import importlib.util
from pathlib import Path
from types import ModuleType

from tystio.agent.kernel.values import MAX_CACHED_CLASSES, init_fields

ROOT = Path(__file__).resolve().parents[2]


def bench() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "bench_recipes", ROOT / "scripts" / "bench_recipes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_rag_recipe_makes_the_same_calls_as_the_blocks_with_fewer_lines() -> None:
    report = await bench().scenario_rag(runs=4, concurrency=2, latency=0)
    recipe, blocks = report["with_recipe"], report["with_blocks"]
    assert recipe["calls_per_run"] == blocks["calls_per_run"]
    assert recipe["calls_per_run"] == {"index-0": 1.0, "index-1": 1.0, "writer": 1.0}
    assert (recipe["code_lines"], blocks["code_lines"]) == (3, 9)
    assert recipe["audit_events_per_run"] - blocks["audit_events_per_run"] == 6


async def test_the_extraction_recipe_makes_the_same_calls_as_the_blocks_with_fewer_lines() -> None:
    report = await bench().scenario_extraction(runs=2, concurrency=2, latency=0)
    recipe, blocks = report["with_recipe"], report["with_blocks"]
    assert recipe["calls_per_run"] == blocks["calls_per_run"] == {"reader": 10.0}
    assert (recipe["code_lines"], blocks["code_lines"]) == (3, 28)
    assert recipe["audit_events_per_run"] - blocks["audit_events_per_run"] == 2


def test_the_dataclass_field_cache_of_json_value_is_bounded() -> None:
    assert init_fields.cache_info().maxsize == MAX_CACHED_CLASSES
