from typing import Any

from tystio.agent.blocks import pii
from tystio.agent.blocks.pii import PiiVerifier
from tystio.agent.sdk import ReleaseDecision, Runtime, Verdict, agent
from tystio.agent.sdk.testing import running, verified
from tystio.packs import us


def test_the_us_profile_sets_the_pii_patterns() -> None:
    assert us.profile.name == "us"
    assert us.profile.settings == {"pii.patterns"}


async def test_a_runtime_with_the_us_profile_masks_us_numbers_without_arguments() -> None:
    async with running(profile=us.profile) as ctx:
        masked = await pii.mask(ctx, "SSN 123-45-6789 phone 202-555-0123")
    assert masked.text == "SSN [social_security_number] phone [phone_number]"


async def test_without_the_profile_us_numbers_are_left_to_arguments() -> None:
    async with running() as ctx:
        unmasked = await pii.mask(ctx, "SSN 123-45-6789")
        masked = await pii.mask(ctx, "SSN 123-45-6789", patterns=us.patterns.PATTERNS)
    assert unmasked.text == "SSN 123-45-6789"
    assert masked.text == "SSN [social_security_number]"


async def test_the_profiled_verifier_checks_what_the_block_masks() -> None:
    verifier = PiiVerifier("pii").with_profile(us.profile)
    assert (await verified(verifier, {"text": "123-45-6789"})).verdict is Verdict.FAIL
    assert (await verified(verifier, {"text": "[social_security_number]"})).verdict is Verdict.PASS


async def test_a_support_reply_is_released_only_with_us_numbers_masked() -> None:
    @agent(requires=["reply.no_pii"])
    async def reply(ctx: Any, message: str, *, mask: bool) -> Any:
        text = (await pii.mask(ctx, message)).text if mask else message
        return await ctx.release({"text": text})

    runtime = Runtime.development(
        agents=[reply],
        profile=us.profile,
        verifiers=[PiiVerifier("reply.no_pii", patterns=us.patterns.PATTERNS)],
    )
    message = "Ship to Denver, sam@example.com, (303) 555-0142"
    async with runtime.run("masked") as ctx:
        masked = await reply(ctx, message, mask=True)
    async with runtime.run("leaked") as ctx:
        leaked = await reply(ctx, message, mask=False)
    assert masked.decision is ReleaseDecision.RELEASE
    assert masked.value == {"text": "Ship to Denver, [email], [phone_number]"}
    assert leaked.decision is not ReleaseDecision.RELEASE
