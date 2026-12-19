from typing import Any

from tystio.agent import App
from tystio.agent.blocks import pii
from tystio.agent.blocks.pii import PiiVerifier
from tystio.agent.sdk import ReleaseDecision, Runtime, Verdict, agent
from tystio.agent.sdk.testing import running, verified
from tystio.packs import jp


def test_the_japan_profile_sets_the_pii_patterns() -> None:
    assert jp.profile.name == "jp"
    assert jp.profile.settings == {"pii.patterns"}


async def test_a_runtime_with_the_japan_profile_masks_japanese_numbers_without_arguments() -> None:
    async with running(profile=jp.profile) as ctx:
        masked = await pii.mask(ctx, "マイナンバー 1234 5678 9018 携帯 090-1234-5678")
    assert masked.text == "マイナンバー [individual_number] 携帯 [mobile_phone]"


async def test_without_the_profile_japanese_numbers_are_left_to_arguments() -> None:
    async with running() as ctx:
        unmasked = await pii.mask(ctx, "携帯 090-1234-5678")
        masked = await pii.mask(ctx, "携帯 090-1234-5678", patterns=jp.patterns.PATTERNS)
    assert unmasked.text == "携帯 090-1234-5678"
    assert masked.text == "携帯 [mobile_phone]"


async def test_the_profiled_verifier_checks_what_the_block_masks() -> None:
    verifier = PiiVerifier("pii").with_profile(jp.profile)
    assert (await verified(verifier, {"text": "03-1234-5678"})).verdict is Verdict.FAIL
    assert (await verified(verifier, {"text": "[landline_phone]"})).verdict is Verdict.PASS


async def test_a_support_reply_is_released_only_with_japanese_numbers_masked() -> None:
    @agent(requires=["reply.no_pii"])
    async def reply(ctx: Any, message: str, *, mask: bool) -> Any:
        text = (await pii.mask(ctx, message)).text if mask else message
        return await ctx.release({"text": text})

    runtime = Runtime.development(
        agents=[reply],
        profile=jp.profile,
        verifiers=[PiiVerifier("reply.no_pii", patterns=jp.patterns.PATTERNS)],
    )
    message = "配送の問い合わせ taro@example.jp 045-123-4567"
    async with runtime.run("masked") as ctx:
        masked = await reply(ctx, message, mask=True)
    async with runtime.run("leaked") as ctx:
        leaked = await reply(ctx, message, mask=False)
    assert masked.decision is ReleaseDecision.RELEASE
    assert masked.value == {"text": "配送の問い合わせ [email] [landline_phone]"}
    assert leaked.decision is not ReleaseDecision.RELEASE


def test_an_app_masks_japanese_numbers_with_the_pack_patterns() -> None:
    app = App.development(audit=None, banner=False, summary=False, profile=jp.profile)

    @app.agent
    async def hide(ctx: Any) -> Any:
        return await pii.mask(ctx, "+81 3 1234 5678 / 050-1234-5678")

    assert app.run(hide).text == "[landline_phone] / [landline_phone]"
