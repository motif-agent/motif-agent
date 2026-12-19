from typing import Any

from tystio.agent.blocks import pii
from tystio.agent.blocks.pii import PiiVerifier
from tystio.agent.sdk import ReleaseDecision, Runtime, Verdict, agent
from tystio.agent.sdk.testing import running, verified
from tystio.packs import cn


def test_the_china_profile_sets_the_pii_patterns() -> None:
    assert cn.profile.name == "cn"
    assert cn.profile.settings == {"pii.patterns"}


async def test_a_runtime_with_the_china_profile_masks_chinese_numbers_without_arguments() -> None:
    async with running(profile=cn.profile) as ctx:
        masked = await pii.mask(ctx, "身份证 110101199003071233 手机 138 1234 5678")
    assert masked.text == "身份证 [resident_number] 手机 [mobile_phone]"


async def test_without_the_profile_chinese_numbers_are_left_to_arguments() -> None:
    async with running() as ctx:
        unmasked = await pii.mask(ctx, "手机 138 1234 5678")
        masked = await pii.mask(ctx, "手机 138 1234 5678", patterns=cn.patterns.PATTERNS)
    assert unmasked.text == "手机 138 1234 5678"
    assert masked.text == "手机 [mobile_phone]"


async def test_the_profiled_verifier_checks_what_the_block_masks() -> None:
    verifier = PiiVerifier("pii").with_profile(cn.profile)
    assert (await verified(verifier, {"text": "13812345678"})).verdict is Verdict.FAIL
    assert (await verified(verifier, {"text": "[mobile_phone]"})).verdict is Verdict.PASS


async def test_a_support_reply_is_released_only_with_chinese_numbers_masked() -> None:
    @agent(requires=["reply.no_pii"])
    async def reply(ctx: Any, message: str, *, mask: bool) -> Any:
        text = (await pii.mask(ctx, message)).text if mask else message
        return await ctx.release({"text": text})

    runtime = Runtime.development(
        agents=[reply],
        profile=cn.profile,
        verifiers=[PiiVerifier("reply.no_pii", patterns=cn.patterns.PATTERNS)],
    )
    message = "请寄到深圳 li@example.com 0755-2345-6789"
    async with runtime.run("masked") as ctx:
        masked = await reply(ctx, message, mask=True)
    async with runtime.run("leaked") as ctx:
        leaked = await reply(ctx, message, mask=False)
    assert masked.decision is ReleaseDecision.RELEASE
    assert masked.value == {"text": "请寄到深圳 [email] [landline_phone]"}
    assert leaked.decision is not ReleaseDecision.RELEASE
