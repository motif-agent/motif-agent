from typing import Any

import pytest

from motif.agent.core.values import json_object
from motif.agent.sdk import Diagnostic, Verdict, VerificationResult
from motif.agent.sdk.testing import verified
from motif.packs.privacy import RetentionVerifier, retention


def released() -> dict[str, Any]:
    return json_object(
        retention.evaluate({"contract": "2021-03-15"}, "2026-12-10", purpose_ended="2021-03-20")
    )


def codes(result: VerificationResult) -> list[tuple[str, str]]:
    return [(item.code, item.target) for item in result.diagnostics]


def test_the_verifier_declares_itself() -> None:
    verifier = RetentionVerifier("privacy.retention")
    assert (verifier.dimension_id, verifier.verifier_id, verifier.verifier_version) == (
        "privacy.retention",
        "retention-obligation",
        "1",
    )


async def test_a_released_judgment_passes_alone_or_inside_a_larger_value() -> None:
    assert await verified(RetentionVerifier("r"), released()) == VerificationResult(Verdict.PASS)
    nested = {"record": {"retention": released()}}
    result = await verified(RetentionVerifier("r", field="record.retention"), nested)
    assert result.verdict is Verdict.PASS
    open_ended = json_object(retention.evaluate({}, "2026-12-10"))
    assert (await verified(RetentionVerifier("r"), open_ended)).verdict is Verdict.PASS


async def test_a_wrong_obligation_until_and_rule_list_fail() -> None:
    wrong = released()
    wrong.update(obligation="retain", until="2031-03-15", applied=["ecommerce_contract"])
    result = await verified(RetentionVerifier("r"), wrong)
    assert codes(result) == [
        ("obligation_mismatch", "obligation"),
        ("until_mismatch", "until"),
        ("applied_mismatch", "applied"),
    ]
    assert result.diagnostics[0].detail == "expected destroy"
    assert result.diagnostics[1].detail == "expected 2026-03-15"


async def test_a_released_open_period_must_stay_open() -> None:
    wrong = json_object(retention.evaluate({}, "2026-12-10"))
    wrong["until"] = "2026-12-31"
    result = await verified(RetentionVerifier("r", field=None), wrong)
    assert codes(result) == [("until_mismatch", "until")]
    assert result.diagnostics[0].detail == "expected None"


@pytest.mark.parametrize("key", ["starts", "on", "purpose_ended", "obligation", "until", "applied"])
async def test_a_missing_field_is_unknown(key: str) -> None:
    partial = released()
    del partial[key]
    result = await verified(RetentionVerifier("r", field="x"), {"x": partial})
    assert result == VerificationResult(Verdict.UNKNOWN, (Diagnostic("field_missing", f"x.{key}"),))


@pytest.mark.parametrize(
    ("key", "value", "target"),
    [
        ("applied", "ecommerce_contract", "applied"),
        ("applied", [1], "applied"),
        ("obligation", 1, "obligation"),
        ("until", ["2026-03-15"], "until"),
        ("starts", {"medical": "2021-03-15"}, ""),
        ("on", "2019-01-01", ""),
    ],
)
async def test_unreadable_fields_fail(key: str, value: Any, target: str) -> None:
    wrong = released()
    wrong[key] = value
    result = await verified(RetentionVerifier("r"), wrong)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == [("field_invalid", target)]


async def test_a_value_that_is_not_a_judgment_is_not_passed() -> None:
    assert codes(await verified(RetentionVerifier("r"), ["retain"])) == [("field_invalid", "")]
    inside = await verified(RetentionVerifier("r", field="a.b"), {"a": {"b": "retain"}})
    assert codes(inside) == [("field_invalid", "a.b")]
    missing = await verified(RetentionVerifier("r", field="a.b"), {"a": 1})
    assert missing == VerificationResult(Verdict.UNKNOWN, (Diagnostic("field_missing", "a.b"),))
