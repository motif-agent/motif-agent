from datetime import date

import pytest

from motif.agent import App
from motif.agent.blocks import date as dates
from motif.agent.blocks import normalize, pii
from motif.agent.sdk import Profile, SdkError, Verdict
from motif.agent.sdk.testing import running, verified
from motif.packs import ko, kr

KOREA = Profile.merge(ko.profile, kr.profile)


def test_the_korean_profiles_set_different_things() -> None:
    assert KOREA.name == "ko+kr"
    assert ko.profile.settings == {"date.rules", "normalize.steps"}
    assert kr.profile.settings == {"pii.patterns"}


async def test_a_runtime_with_the_korean_profile_reads_korean_without_arguments() -> None:
    async with running(profile=KOREA) as ctx:
        masked = await pii.mask(ctx, "주민 900101-1234567 전화 010-1234-5678")
        tomorrow = await dates.resolve(ctx, "내일", today=date(2026, 11, 30))
        cleaned = await normalize.normalize(ctx, " ＡㅋＢ ")
    assert masked.text == "주민 [resident_number] 전화 [mobile_phone]"
    assert tomorrow.value == date(2026, 12, 1)
    assert cleaned == "AㅋB"


async def test_without_the_profile_korean_data_is_left_to_arguments() -> None:
    async with running() as ctx:
        masked = await pii.mask(ctx, "전화 010-1234-5678")
        tomorrow = await dates.resolve(ctx, "내일", today=date(2026, 11, 30))
    assert masked.text == "전화 010-1234-5678"
    assert tomorrow.value is None


async def test_the_profiled_verifier_checks_what_the_block_masks() -> None:
    verifier = pii.PiiVerifier("pii").with_profile(KOREA)
    assert (await verified(verifier, {"text": "010-1234-5678"})).verdict is Verdict.FAIL


async def test_an_app_takes_the_profile_once() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False, profile=KOREA)

    @app.agent()
    async def masked(ctx: object, text: str) -> str:
        return (await pii.mask(ctx, text)).text  # type: ignore[arg-type]

    assert await app.arun(masked, text="010-1234-5678") == "[mobile_phone]"
    with pytest.raises(SdkError, match="not also in runtime_options"):
        App.development(audit=None, banner=False, profile=KOREA, runtime_options={"profile": KOREA})
