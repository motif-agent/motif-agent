from datetime import date, datetime
from typing import Any

import pytest

from block_fakes import codes, plain, running, scripted, verified
from locale_fakes import resolve_day_words
from motif.agent.blocks import date as dates
from motif.agent.blocks.date import (
    DateInvalid,
    DateVerifier,
    ResolvedDate,
)
from motif.agent.blocks.date.service import resolve_by_iso
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import Verdict

TODAY = date(2026, 11, 29)


async def test_date_resolve_decides_by_rules_without_asking_the_model() -> None:
    model = scripted({"date": "2000-01-01"})
    async with running(model.provider) as ctx:
        iso = await dates.resolve(ctx, "2026-12-25", today=TODAY, model=model.provider)
        unknown = await dates.resolve(ctx, "tomorrow", today=TODAY)
        tomorrow = await dates.resolve(ctx, "내일", today=TODAY, rules=resolve_day_words)
        month_end = await dates.resolve(
            ctx, "월말까지는 아니고 월말", today=TODAY, rules=resolve_day_words
        )
    assert iso == ResolvedDate(date(2026, 12, 25), "rules")
    assert unknown == ResolvedDate(None, "rules")
    assert tomorrow == ResolvedDate(date(2026, 11, 30), "rules")
    assert month_end == ResolvedDate(None, "rules")
    assert model.calls == 0


async def test_date_resolve_reads_with_the_rules_it_is_given() -> None:
    model = scripted({"date": "2026-12-24"})
    async with running(model.provider) as ctx:
        korean = await dates.resolve(ctx, "내일", today=TODAY, rules=resolve_day_words)
        iso = await dates.resolve(ctx, " 2026-12-25 ", today=TODAY, rules=resolve_by_iso)
        passed = await dates.resolve(
            ctx, "내일", today=TODAY, model=model.provider, rules=resolve_by_iso
        )
    assert korean == ResolvedDate(date(2026, 11, 30), "rules")
    assert iso == ResolvedDate(date(2026, 12, 25), "rules")
    assert passed == ResolvedDate(date(2026, 12, 24), "model")
    assert model.calls == 1


@pytest.mark.parametrize("expression", ["2026-02-30", "2026-1-5", "on 2026-12-25", "내일"])
def test_iso_rules_read_only_one_whole_existing_iso_date(expression: str) -> None:
    assert resolve_by_iso(expression, TODAY) is None


async def test_date_resolve_asks_the_model_when_rules_do_not_decide() -> None:
    model = scripted({"date": "2026-12-24"})
    async with running(model.provider) as ctx:
        answered = await dates.resolve(
            ctx, "크리스마스 이브", today=TODAY, model=model.provider, prompt="resolve"
        )
    assert answered == ResolvedDate(date(2026, 12, 24), "model")
    assert plain(model.requests) == [
        ModelRequest("resolve", "크리스마스 이브", {"today": "2026-11-29", "weekday": 6})
    ]


async def test_date_resolve_accepts_a_model_that_cannot_resolve() -> None:
    model = scripted({"date": None})
    async with running(model.provider) as ctx:
        answered = await dates.resolve(ctx, "언젠가", today=TODAY, model=model.provider)
    assert answered == ResolvedDate(None, "model")
    assert model.requests[0].instruction.startswith("Resolve the date")


async def test_date_resolve_reads_an_empty_prompt_as_the_default() -> None:
    model = scripted({"date": None})
    async with running(model.provider) as ctx:
        await dates.resolve(ctx, "언젠가", today=TODAY, model=model.provider, prompt="")
    assert model.requests[0].instruction.startswith("Resolve the date")


@pytest.mark.parametrize(
    "bad",
    [{}, {"date": "2026-02-30"}, {"date": "2026/12/24"}, {"date": "26-12-24"}, {"date": 20261224}],
)
async def test_date_resolve_retries_then_refuses_invalid_model_dates(bad: Any) -> None:
    retried = scripted(bad, {"date": "2026-12-24"})
    async with running(retried.provider) as ctx:
        answered = await dates.resolve(
            ctx, "언젠가", today=TODAY, model=retried.provider, attempts=2
        )
    assert answered.value == date(2026, 12, 24)
    assert retried.calls == 2

    exhausted = scripted(bad)
    async with running(exhausted.provider) as ctx:
        with pytest.raises(DateInvalid):
            await dates.resolve(ctx, "언젠가", today=TODAY, model=exhausted.provider, attempts=2)
    assert exhausted.calls == 2


async def test_date_resolve_refuses_non_object_answers_and_unregistered_models() -> None:
    model = scripted(["2026-12-24"])
    async with running(model.provider) as ctx:
        with pytest.raises(ModelResponseInvalid, match="must be a JSON object"):
            await dates.resolve(ctx, "언젠가", today=TODAY, model=model.provider)
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await dates.resolve(ctx, "언젠가", today=TODAY, model=model.provider)


@pytest.mark.parametrize(
    ("expression", "today", "options", "message"),
    [
        ("  ", TODAY, {}, "expression: must not be empty"),
        ("내일", datetime(2026, 11, 29, 9), {}, "today: must be a date without a time"),
        ("내일", TODAY, {"prompt": "p"}, "prompt: is only used with a model"),
        ("내일", TODAY, {"attempts": 0}, "attempts: must be at least 1"),
        ("내일", TODAY, {"rules": "ko"}, "rules: must be a function"),
    ],
)
async def test_date_resolve_refuses_inconsistent_arguments(
    expression: str, today: date, options: dict[str, Any], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await dates.resolve(ctx, expression, today=today, **options)


async def test_date_verifier_passes_a_date_in_range() -> None:
    verifier = DateVerifier("blocks.date", earliest=date(2026, 1, 1), latest=date(2026, 12, 31))
    assert (await verified(verifier, {"date": "2026-01-01"})).verdict is Verdict.PASS
    assert (await verified(verifier, {"date": "2026-12-31"})).verdict is Verdict.PASS
    open_ended = DateVerifier("blocks.date", field="trip.start", verifier_id="d")
    assert (await verified(open_ended, {"trip": {"start": "1999-12-31"}})).verdict is Verdict.PASS


@pytest.mark.parametrize(
    ("subject", "code"),
    [
        ({"date": "2025-12-31"}, "date_out_of_range"),
        ({"date": "2027-01-01"}, "date_out_of_range"),
        ({"date": "2026-02-29"}, "date_invalid"),
        ({"date": "2026-1-5"}, "date_invalid"),
        ({"date": "20260105"}, "date_invalid"),
        ({"date": None}, "date_invalid"),
        ({"day": "2026-05-05"}, "date_invalid"),
        ("2026-05-05", "date_invalid"),
    ],
)
async def test_date_verifier_fails_invalid_or_out_of_range_dates(subject: Any, code: str) -> None:
    verifier = DateVerifier("blocks.date", earliest=date(2026, 1, 1), latest=date(2026, 12, 31))
    result = await verified(verifier, subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == (code,)
