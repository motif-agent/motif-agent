from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.blocks import pii
from tystio.agent.blocks.pii import PiiVerifier
from tystio.agent.sdk import ReleaseDecision, Runtime, SdkError, Verdict, agent
from tystio.agent.sdk.testing import running, verified
from tystio.packs import kr


def test_the_korea_profile_sets_the_pii_patterns() -> None:
    assert kr.profile.name == "kr"
    assert kr.profile.settings == {"pii.patterns"}


async def test_a_runtime_with_the_korea_profile_masks_korean_numbers_without_arguments() -> None:
    async with running(profile=kr.profile) as ctx:
        masked = await pii.mask(ctx, "주민 900101-1234567 전화 010-1234-5678")
    assert masked.text == "주민 [resident_number] 전화 [mobile_phone]"


async def test_without_the_profile_korean_numbers_are_left_to_arguments() -> None:
    async with running() as ctx:
        unmasked = await pii.mask(ctx, "전화 010-1234-5678")
        masked = await pii.mask(ctx, "전화 010-1234-5678", patterns=kr.patterns.PATTERNS)
    assert unmasked.text == "전화 010-1234-5678"
    assert masked.text == "전화 [mobile_phone]"


async def test_the_profiled_verifier_checks_what_the_block_masks() -> None:
    verifier = PiiVerifier("pii").with_profile(kr.profile)
    assert (await verified(verifier, {"text": "010-1234-5678"})).verdict is Verdict.FAIL
    assert (await verified(verifier, {"text": "[mobile_phone]"})).verdict is Verdict.PASS


async def test_a_support_reply_is_released_only_with_korean_numbers_masked() -> None:
    @agent(requires=["reply.no_pii"])
    async def reply(ctx: Any, message: str, *, mask: bool) -> Any:
        text = (await pii.mask(ctx, message)).text if mask else message
        return await ctx.release({"text": text})

    runtime = Runtime.development(
        agents=[reply],
        profile=kr.profile,
        verifiers=[PiiVerifier("reply.no_pii", patterns=kr.patterns.PATTERNS)],
    )
    message = "부산으로 배송 문의 hong@example.com 02-123-4567"
    async with runtime.run("masked") as ctx:
        masked = await reply(ctx, message, mask=True)
    async with runtime.run("leaked") as ctx:
        leaked = await reply(ctx, message, mask=False)
    assert masked.decision is ReleaseDecision.RELEASE
    assert masked.value == {"text": "부산으로 배송 문의 [email] [landline_phone]"}
    assert leaked.decision is not ReleaseDecision.RELEASE


async def test_an_app_takes_the_profile_once() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False, profile=kr.profile)

    @app.agent()
    async def masked(ctx: object, text: str) -> str:
        return (await pii.mask(ctx, text)).text  # type: ignore[arg-type]

    assert await app.arun(masked, text="010-1234-5678") == "[mobile_phone]"
    with pytest.raises(SdkError, match="not also in runtime_options"):
        App.development(
            audit=None, banner=False, profile=kr.profile, runtime_options={"profile": kr.profile}
        )
