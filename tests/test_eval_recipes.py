import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "eval_recipes", ROOT / "scripts" / "eval_recipes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_offline_reference_scores_perfectly_so_the_harness_counts_correctly() -> None:
    evaluation = harness()
    report = await evaluation.evaluate(evaluation.offline_reference(), measured=False)
    assert report["quality_measured"] is False
    scores = [
        value
        for name, section in report.items()
        if isinstance(section, dict)
        for key, value in section.items()
        if key != "questions_asked"
    ]
    assert scores and all(score == 1.0 for score in scores)
    assert report["slot_filling"]["questions_asked"] == 1


async def test_a_model_that_answers_nothing_scores_zero_and_raises_nothing() -> None:
    evaluation = harness()
    from block_fakes import scripted

    silent = scripted({}, name="llm").provider
    report = await evaluation.evaluate(silent, measured=True)
    assert report["grounded_rag"]["released_with_valid_citations"] == 0.0
    assert report["grounded_rag"]["withheld_when_unanswerable"] == 1.0
    assert report["safe_sql"]["result_accuracy"] == 0.0
    assert report["document_extraction"]["field_accuracy"] == 0.0
