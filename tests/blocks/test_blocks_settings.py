import pytest

from block_fakes import running
from tystio.agent.blocks import extract, guardrail
from tystio.agent.blocks.extract import EntityType
from tystio.agent.blocks.guardrail import GuardrailDecision, LengthCheck, PatternCheck
from tystio.agent.sdk import Profile, SdkError

LIBRARY = {"order": (r"ORD-\d+",), "invoice": (r"INV-\d+",), "unused": (r"X-\d+",)}


async def test_extract_takes_the_patterns_of_candidate_types_from_the_library() -> None:
    profile = Profile("orders", {extract.library: LIBRARY})
    async with running(profile=profile) as ctx:
        found = await extract.extract(ctx, "ORD-1 and INV-2 and X-3", ["order"])
        both = await extract.extract(
            ctx, "ORD-1 and INV-2", [EntityType("invoice", patterns=[r"INV-\d"]), "order"]
        )
        given = await extract.extract(
            ctx, "ORD-1 INV-2", ["invoice"], library={"invoice": (r"INV-9",)}
        )
    assert [(e.type, e.text) for e in found.entities] == [("order", "ORD-1")]
    assert [(e.type, e.text) for e in both.entities] == [("order", "ORD-1"), ("invoice", "INV-2")]
    assert given.entities == ()


async def test_extract_still_needs_patterns_or_a_model_and_checks_the_library() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="give patterns"):
            await extract.extract(ctx, "ORD-1", ["order"], library={"invoice": ("INV",)})
        with pytest.raises(
            ValueError, match="library.order: rule 1 is not a valid regular expression"
        ):
            await extract.extract(ctx, "ORD-1", ["order"], library={"order": ("(",)})


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("ORD", "library: must map each type to its patterns"),
        ({"": ("x",)}, "library: each type must be a non-empty string"),
        ({"order": "ORD"}, "library.order: must be a sequence of strings, not one string"),
        ({"order": (1,)}, "library.order: rule 1 is not a valid regular expression"),
    ],
)
def test_an_unusable_library_is_refused_when_the_profile_is_made(
    value: object, message: str
) -> None:
    with pytest.raises(SdkError, match=message):
        Profile("bad", {extract.library: value})


async def test_guardrail_runs_the_profile_baseline_after_the_given_checks() -> None:
    secret = PatternCheck("secret", [r"(?i)password"], reason_code="secret")
    profile = Profile("policy", {guardrail.baseline: (secret,)})
    async with running(profile=profile) as ctx:
        leaked = await guardrail.guardrail(
            ctx, "my password", [LengthCheck(maximum=50)], stage="output"
        )
        clean = await guardrail.guardrail(ctx, "hello", [LengthCheck(maximum=50)], stage="output")
        alone = await guardrail.guardrail(ctx, "my password", [], stage="output")
    assert alone.decision is GuardrailDecision.BLOCK
    assert leaked.decision is GuardrailDecision.BLOCK
    assert [f.check_id for f in leaked.findings] == ["secret"]
    assert clean.allowed


def test_an_unusable_baseline_is_refused_when_the_profile_is_made() -> None:
    with pytest.raises(SdkError, match="must be a sequence of guardrail checks"):
        Profile("bad", {guardrail.baseline: "length"})


async def test_a_caller_cannot_drop_the_profile_baseline_by_giving_its_own() -> None:
    secret = PatternCheck("secret", [r"(?i)password"], reason_code="secret")
    shout = PatternCheck("shout", [r"!!"], reason_code="shout")
    profile = Profile("policy", {guardrail.baseline: (secret,)})
    async with running(profile=profile) as ctx:
        emptied = await guardrail.guardrail(ctx, "my password", [], stage="output", baseline=())
        added = await guardrail.guardrail(
            ctx, "my password!!", [], stage="output", baseline=[shout, secret]
        )
        with pytest.raises(SdkError, match="baseline: must be a sequence"):
            await guardrail.guardrail(ctx, "x", [], stage="output", baseline=shout)  # type: ignore[arg-type]
    assert [f.check_id for f in emptied.findings] == ["secret"]
    assert [f.check_id for f in added.findings] == ["shout"]
    assert added.decision is GuardrailDecision.BLOCK


async def test_without_a_profile_an_empty_baseline_and_no_checks_are_refused() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="checks: must not be empty"):
            await guardrail.guardrail(ctx, "x", [], stage="output", baseline=())
