from typing import Any

import pytest

from block_fakes import EventLog, codes, running, verified
from tystio.agent.blocks import json_value
from tystio.agent.blocks.reconcile import Mismatch, ReconciliationVerifier, reconcile
from tystio.agent.sdk import Verdict

LEDGER = [
    {"id": 1, "amount": "19.99", "status": "paid"},
    {"id": 2, "amount": "5.00", "status": "paid"},
    {"id": 3, "amount": "7.50", "status": "refunded"},
]
BANK = [
    {"id": 1, "amount": "19.99", "status": "paid"},
    {"id": 2, "amount": "5.01", "status": "paid"},
    {"id": 4, "amount": "1.00", "status": "paid"},
]


async def test_records_are_matched_by_key_and_every_difference_is_listed() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        result = await reconcile(ctx, LEDGER, BANK, key="id")
    assert result.matched == ((1,),)
    assert result.mismatched == (Mismatch((2,), "amount", "5.00", "5.01"),)
    assert result.only_left == ((3,),) and result.only_right == ((4,),)
    assert not result.consistent
    assert {"role": "reconcile", "reconciled": "differences"} in log.block_annotations()


async def test_a_tolerance_compares_numbers_written_as_text_or_numbers() -> None:
    async with running() as ctx:
        result = await reconcile(
            ctx,
            LEDGER[:2],
            [{**BANK[0], "amount": 19.99}, BANK[1]],
            key="id",
            tolerance={"amount": "0.01"},
        )
    assert result.consistent and result.matched == ((1,), (2,))


async def test_numbers_match_by_value_and_text_never_matches_a_number_without_a_tolerance() -> None:
    async with running() as ctx:
        numbers = await reconcile(ctx, [{"id": 1, "n": 1}], [{"id": 1, "n": 1.0}], key="id")
        mixed = await reconcile(ctx, [{"id": 1, "n": "1"}], [{"id": 1, "n": 1}], key="id")
        flags = await reconcile(ctx, [{"id": 1, "n": True}], [{"id": 1, "n": 1}], key="id")
    assert numbers.consistent
    assert not mixed.consistent and not flags.consistent


async def test_a_key_seen_twice_on_one_side_is_reported_and_not_guessed() -> None:
    async with running() as ctx:
        result = await reconcile(ctx, [*LEDGER, LEDGER[0]], BANK, key="id")
    assert result.duplicated == ((1,),)
    assert (1,) not in result.matched


async def test_compound_keys_and_selected_fields() -> None:
    left = [{"day": "d1", "shop": "a", "total": 3, "note": "x"}]
    right = [{"day": "d1", "shop": "a", "total": 3, "note": "y"}]
    async with running() as ctx:
        result = await reconcile(ctx, left, right, key=["day", "shop"], fields=["total"])
    assert result.matched == (("d1", "a"),) and result.consistent


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"key": []}, "key: name at least one field"),
        ({"key": "id", "fields": "amount"}, "fields: must be a sequence"),
        ({"key": "id", "fields": ["id"]}, "fields: must not repeat a key field"),
        ({"key": "id", "tolerance": {"amount": "-1"}}, "tolerance: 'amount' must be"),
        ({"key": "missing"}, "left: a record has no key field missing"),
    ],
)
async def test_inconsistent_arguments_are_refused(options: dict[str, Any], message: str) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await reconcile(ctx, LEDGER, BANK, **options)


async def test_the_verifier_recomputes_the_result_from_the_two_record_sets() -> None:
    async with running() as ctx:
        honest = json_value(await reconcile(ctx, LEDGER, BANK, key="id"))
    checker = ReconciliationVerifier("ledger.reconciled", key="id")
    hidden = {**honest, "mismatched": []}
    assert (await verified(checker, honest, [LEDGER, BANK])).verdict is Verdict.PASS
    failed = await verified(checker, hidden, [LEDGER, BANK])
    assert failed.verdict is Verdict.FAIL and codes(failed) == ("reconciliation_mismatch",)
    missing = await verified(checker, honest, [LEDGER])
    assert missing.verdict is Verdict.UNKNOWN and codes(missing) == ("evidence_missing",)
    broken = await verified(checker, honest, [LEDGER, "not records"])
    assert codes(broken) == ("evidence_not_records",)
    keyless = await verified(checker, honest, [LEDGER, [{"amount": 1}]])
    assert codes(keyless) == ("evidence_not_records",)


async def test_the_verifier_is_unknown_about_records_it_cannot_compare() -> None:
    unhashable = [{"id": [1], "amount": 1}]
    checker = ReconciliationVerifier("ledger.reconciled", key="id", tolerance={"amount": "1"})
    result = await verified(checker, {}, [unhashable, unhashable])
    assert result.verdict is Verdict.UNKNOWN and codes(result) == ("evidence_not_records",)


@pytest.mark.parametrize(
    ("left", "right", "tolerance", "consistent"),
    [
        ("9.99e999999", "-9.99e999999", "1e999999", False),
        ("1e999999", "-1e-999999", "1e999999", False),
        ("1e999999", "1e999999", "1e-999999", True),
        ("1.0000000000000000000000000000001", "1", "1e-31", True),
        ("1.00000000000000000000000000000011", "1", "1e-31", False),
    ],
)
async def test_a_tolerance_compares_numbers_of_any_size_exactly_without_overflow(
    left: str, right: str, tolerance: str, consistent: bool
) -> None:
    async with running() as ctx:
        result = await reconcile(
            ctx,
            [{"id": 1, "amount": left}],
            [{"id": 1, "amount": right}],
            key="id",
            tolerance={"amount": tolerance},
        )
    assert result.consistent is consistent


async def test_a_float_tolerance_is_refused() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="tolerance: 'amount' must be a non-negative Decimal"):
            await reconcile(ctx, LEDGER, BANK, key="id", tolerance={"amount": 0.1})  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="tolerance: 'amount' must be a non-negative Decimal"):
        ReconciliationVerifier("ledger.reconciled", key="id", tolerance={"amount": 0.1})  # type: ignore[dict-item]
