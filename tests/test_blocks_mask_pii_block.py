from typing import Any

import pytest

from block_fakes import codes, running, verified
from motif.agent.blocks.mask_pii import (
    DEFAULT_PATTERNS,
    Masked,
    PiiFinding,
    PiiVerifier,
    find_pii,
    mask_pii,
)
from motif.agent.sdk import Verdict

TEXT = "Call 010-1234-5678 or mail kim@example.com"


async def test_mask_pii_block_masks_every_finding_with_its_kind() -> None:
    async with running() as ctx:
        masked = await mask_pii(ctx, TEXT)
    assert masked == Masked(
        "Call [mobile_phone] or mail [email]",
        (PiiFinding("mobile_phone", 5, 18), PiiFinding("email", 27, 42)),
    )


async def test_mask_pii_block_uses_a_custom_mask_and_patterns() -> None:
    patterns = {"order": [r"ORD-\d+"], "phone": [r"010-\d{4}-\d{4}"]}
    async with running() as ctx:
        masked = await mask_pii(ctx, "ORD-77 by 010-1234-5678", patterns=patterns, mask="<{kind}>")
        constant = await mask_pii(ctx, TEXT, mask="***")
        clean = await mask_pii(ctx, "nothing here")
    assert masked.text == "<order> by <phone>"
    assert constant.text == "Call *** or mail ***"
    assert clean == Masked("nothing here", ())


def test_find_pii_prefers_the_longest_overlapping_match() -> None:
    patterns = {"short": [r"\d{3}"], "long": [r"\d{3}-\d{4}"], "empty": [r"x*"]}
    assert find_pii("123-4567 89", patterns) == (PiiFinding("long", 0, 8),)
    assert find_pii("", DEFAULT_PATTERNS) == ()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"patterns": {}}, "patterns: must not be empty"),
        ({"patterns": {"": ["x"]}}, "kind must not be empty"),
        ({"patterns": {"id": []}}, "kind 'id' has no pattern"),
        ({"patterns": {"id": ["(x"]}}, "kind 'id' has an invalid pattern"),
        ({"mask": "{other}"}, "may only use the {kind} placeholder"),
        ({"mask": "{0}"}, "may only use the {kind} placeholder"),
        ({"mask": "{kind"}, "may only use the {kind} placeholder"),
        ({"mask": "{kind[0]}"}, "may only use the {kind} placeholder"),
    ],
)
async def test_mask_pii_block_refuses_unusable_patterns_and_masks(
    options: dict[str, Any], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await mask_pii(ctx, TEXT, **options)


async def test_mask_pii_block_refuses_non_text() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="text: must be a string"):
            await mask_pii(ctx, 1234)  # type: ignore[arg-type]


@pytest.mark.xfail(
    strict=True,
    reason="require_usable_mask does not catch AttributeError: '{kind.x}' escapes as "
    "AttributeError instead of the documented ValueError",
)
async def test_a_mask_with_attribute_access_is_refused_as_a_value_error() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="may only use the {kind} placeholder"):
            await mask_pii(ctx, TEXT, mask="{kind.nope}")


@pytest.mark.xfail(
    strict=True,
    reason="require_usable_mask accepts '{kind.upper}', so the masked text carries the repr "
    "of a bound method (with a memory address) instead of the kind",
)
async def test_a_mask_naming_an_attribute_of_kind_is_refused() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="may only use the {kind} placeholder"):
            await mask_pii(ctx, TEXT, mask="{kind.upper}")


async def test_pii_verifier_reports_masked_paths_and_kinds() -> None:
    result = await verified(
        PiiVerifier("blocks.pii"), {"note": TEXT, "kim@example.com": "contact", "n": 1}
    )
    assert result.verdict is Verdict.FAIL
    assert set(codes(result)) == {"pii_found"}
    assert {(item.target, item.detail) for item in result.diagnostics} == {
        ("note", "mobile_phone"),
        ("note", "email"),
        ("[email]", "email"),
    }


async def test_pii_verifier_with_custom_patterns_and_fields() -> None:
    verifier = PiiVerifier(
        "blocks.pii", patterns={"order": [r"ORD-\d+"]}, fields=["a.b"], verifier_id="orders"
    )
    assert verifier.verifier_id == "orders"
    assert (await verified(verifier, {"a": {"b": "ORD-1"}})).verdict is Verdict.FAIL
    assert (await verified(verifier, {"a": {"b": TEXT}, "c": "ORD-1"})).verdict is Verdict.PASS
    unknown = await verified(verifier, {"a": {}})
    assert unknown.verdict is Verdict.UNKNOWN
    assert [(item.code, item.target) for item in unknown.diagnostics] == [("field_missing", "a.b")]
    with pytest.raises(ValueError, match="patterns: must not be empty"):
        PiiVerifier("blocks.pii", patterns={})
