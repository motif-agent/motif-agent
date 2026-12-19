from typing import Any

import pytest

from block_fakes import codes, running, verified
from tystio.agent.blocks import pii
from tystio.agent.blocks.common import MAX_TEXT_CHARS
from tystio.agent.blocks.pii import DEFAULT_PATTERNS, Masked, PiiFinding, PiiVerifier
from tystio.agent.blocks.pii.service import masked_text
from tystio.agent.sdk import Verdict

TEXT = "Pay 4111 1111 1111 1111 or mail kim@example.com"


async def test_pii_mask_block_masks_every_finding_with_its_kind() -> None:
    async with running() as ctx:
        masked = await pii.mask(ctx, TEXT)
    assert masked == Masked(
        "Pay [card_number] or mail [email]",
        (PiiFinding("card_number", 4, 23), PiiFinding("email", 32, 47)),
    )


async def test_pii_mask_block_uses_a_custom_mask_and_patterns() -> None:
    patterns = {"order": [r"ORD-\d+"], "phone": [r"010-\d{4}-\d{4}"]}
    async with running() as ctx:
        masked = await pii.mask(ctx, "ORD-77 by 010-1234-5678", patterns=patterns, mask="<{kind}>")
        constant = await pii.mask(ctx, TEXT, mask="***")
        clean = await pii.mask(ctx, "nothing here")
    assert masked.text == "<order> by <phone>"
    assert constant.text == "Pay *** or mail ***"
    assert clean == Masked("nothing here", ())


def test_pii_detect_prefers_the_longest_overlapping_match() -> None:
    patterns = {"short": [r"\d{3}"], "long": [r"\d{3}-\d{4}"], "empty": [r"x*"]}
    assert pii.detect("123-4567 89", patterns) == (PiiFinding("long", 0, 8),)
    assert pii.detect("", DEFAULT_PATTERNS) == ()


def test_pii_detect_keeps_the_rest_of_a_match_that_runs_past_an_earlier_one() -> None:
    patterns = {"a": ["abc"], "b": ["bcdef"], "c": ["ef"]}
    findings = pii.detect("abcdefg", patterns)
    assert findings == (PiiFinding("a", 0, 3), PiiFinding("b", 3, 6))
    assert masked_text("abcdefg", findings, "[{kind}]") == "[a][b]g"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"patterns": {}}, "patterns: must not be empty"),
        ({"patterns": {"": ["x"]}}, "kind must be a non-empty string"),
        ({"patterns": {"id": []}}, "kind 'id' has no pattern"),
        ({"patterns": {"id": ["(x"]}}, "patterns.id: rule 1 is not a valid regular expression"),
        ({"mask": "{other}"}, "may only use the {kind} placeholder"),
        ({"mask": "{0}"}, "may only use the {kind} placeholder"),
        ({"mask": "{kind"}, "may only use the {kind} placeholder"),
        ({"mask": "{kind[0]}"}, "may only use the {kind} placeholder"),
    ],
)
async def test_pii_mask_block_refuses_unusable_patterns_and_masks(
    options: dict[str, Any], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await pii.mask(ctx, TEXT, **options)


async def test_pii_mask_block_refuses_non_text() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="text: must be a string"):
            await pii.mask(ctx, 1234)  # type: ignore[arg-type]


async def test_pii_mask_and_detect_refuse_text_over_the_character_limit() -> None:
    long = "x" * (MAX_TEXT_CHARS + 1)
    async with running() as ctx:
        with pytest.raises(
            ValueError,
            match=f"^blocks/pii/block.py: text: must not exceed {MAX_TEXT_CHARS} characters$",
        ):
            await pii.mask(ctx, long)
    with pytest.raises(
        ValueError,
        match=f"^blocks/pii/service.py: text: must not exceed {MAX_TEXT_CHARS} characters$",
    ):
        pii.detect(long, DEFAULT_PATTERNS)
    assert pii.detect("x" * MAX_TEXT_CHARS, DEFAULT_PATTERNS) == ()


async def test_pii_verifier_refuses_text_over_the_character_limit() -> None:
    with pytest.raises(ValueError, match=f"text: must not exceed {MAX_TEXT_CHARS} characters"):
        await verified(PiiVerifier("blocks.pii"), {"note": "x" * (MAX_TEXT_CHARS + 1)})


async def test_a_mask_with_attribute_access_is_refused_as_a_value_error() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="may only use the {kind} placeholder"):
            await pii.mask(ctx, TEXT, mask="{kind.nope}")


async def test_a_mask_naming_an_attribute_of_kind_is_refused() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="may only use the {kind} placeholder"):
            await pii.mask(ctx, TEXT, mask="{kind.upper}")


async def test_pii_verifier_reports_masked_paths_and_kinds() -> None:
    result = await verified(
        PiiVerifier("blocks.pii"), {"note": TEXT, "kim@example.com": "contact", "n": 1}
    )
    assert result.verdict is Verdict.FAIL
    assert set(codes(result)) == {"pii_found"}
    assert {(item.target, item.detail) for item in result.diagnostics} == {
        ("note", "card_number"),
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
    assert unknown.verdict is Verdict.FAIL
    assert [(item.code, item.target) for item in unknown.diagnostics] == [("field_missing", "a.b")]
    with pytest.raises(ValueError, match="patterns: must not be empty"):
        PiiVerifier("blocks.pii", patterns={})
