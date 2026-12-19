import datetime
from typing import Any

import pytest

from block_fakes import EventLog, running, verified
from tystio.agent.blocks import date, normalize, pii
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.sdk import (
    Context,
    OutputGate,
    Profile,
    Runtime,
    SdkError,
    Setting,
    Verdict,
    block,
)
from tystio.agent.sdk.execution.assembly import profiled_verifiers
from tystio.agent.sdk.execution.runtime import services_of

greeting: Setting[str] = Setting("greet.word", check=lambda value: _require_text(value))


def _require_text(value: object) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError("must be a non-empty string")


@block(role="greet", settings=[greeting])
async def greet(ctx: Context, name: str, *, word: str = "hello") -> str:
    return f"{word} {name}"


def test_a_setting_is_named_subject_dot_parameter() -> None:
    assert (greeting.name, greeting.parameter) == ("greet.word", "word")
    assert repr(greeting) == "Setting('greet.word')"
    with pytest.raises(SdkError, match="must be '<subject>.<parameter>'"):
        Setting("word")
    with pytest.raises(SdkError, match="with no underscores"):
        Setting("greet.the_word")


def test_a_profile_checks_its_values_when_it_is_made() -> None:
    profile = Profile("polite", {greeting: "good day"})
    tone = Setting[int]("greet.volume")
    assert Profile("loose", {tone: 3}).get(tone) == 3
    assert profile.get(greeting) == "good day"
    assert greeting in profile and profile.settings == {"greet.word"}
    assert repr(profile) == "Profile('polite', settings=['greet.word'])"
    with pytest.raises(SdkError, match="setting greet.word: must be a non-empty string"):
        Profile("polite", {greeting: ""})
    with pytest.raises(SdkError, match="setting pii.patterns: .*patterns: must not be empty"):
        Profile("kr", {pii.patterns: {}})
    with pytest.raises(SdkError, match="keys must be Setting objects"):
        Profile("polite", {"greet.word": "hi"})  # type: ignore[dict-item]
    with pytest.raises(SdkError, match="profile name"):
        Profile("Polite", {})
    with pytest.raises(SdkError, match="has no date.rules"):
        profile.get(date.rules)


def test_profiles_merge_when_they_set_different_things() -> None:
    merged = Profile.merge(Profile("polite", {greeting: "hi"}), Profile("iso", {}))
    assert merged.name == "polite+iso"
    assert merged.get(greeting) == "hi"
    with pytest.raises(SdkError, match="profile name"):
        Profile("polite+iso", {})
    with pytest.raises(SdkError, match="greet.word is set by both polite and casual"):
        Profile.merge(Profile("polite", {greeting: "hi"}), Profile("casual", {greeting: "yo"}))
    with pytest.raises(SdkError, match="at least one profile"):
        Profile.merge()


async def test_a_block_takes_left_out_arguments_from_the_runtime_profile() -> None:
    log = EventLog()
    async with running(log=log, profile=Profile("polite", {greeting: "good day"})) as ctx:
        assert await greet(ctx, "Kim") == "good day Kim"
        assert await greet(ctx, "Lee", word="hey") == "hey Lee"
    started = [event.attributes for event in log.of(AuditEventType.BLOCK_STARTED)]
    assert [attributes.get("profile") for attributes in started] == ["polite", None]
    assert [attributes["role"] for attributes in started] == ["greet", "greet"]
    [run] = log.of(AuditEventType.RUN_STARTED)
    assert run.attributes["profile"] == "polite"


async def test_without_a_profile_the_block_default_holds() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        assert await greet(ctx, "Kim") == "hello Kim"
    async with running(profile=Profile("empty", {})) as ctx:
        assert await greet(ctx, "Kim") == "hello Kim"
    [run] = log.of(AuditEventType.RUN_STARTED)
    assert "profile" not in run.attributes


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ([Setting("greet.tone")], "needs a keyword-only parameter 'tone'"),
        ([Setting("greet.name")], "needs a keyword-only parameter 'name'"),
        ([greeting, Setting("other.word")], "'word' is set twice"),
        (["greet.word"], "must be Setting objects"),
    ],
)
def test_a_block_declares_only_its_own_keyword_only_parameters(
    settings: list[Any], message: str
) -> None:
    async def greet_again(ctx: Context, name: str, *, word: str = "hi") -> str:
        return word

    with pytest.raises(SdkError, match=message):
        block(role="greet_again", settings=settings)(greet_again)


def test_a_runtime_refuses_a_profile_that_is_not_one() -> None:
    with pytest.raises(SdkError, match="profile: must be a Profile"):
        Runtime.development(profile="ko")  # type: ignore[arg-type]


async def test_the_pii_verifier_takes_patterns_from_the_profile_unless_given() -> None:
    orders = Profile("orders", {pii.patterns: {"order": (r"ORD-\d+",)}})
    plain, explicit = pii.PiiVerifier("demo.pii"), pii.PiiVerifier("pii", patterns={"x": ("X",)})
    profiled, kept = profiled_verifiers([plain, explicit], orders)
    assert kept is explicit
    assert profiled_verifiers([plain], None) == (plain,)
    assert profiled_verifiers([plain], Profile("empty", {})) == (plain,)
    assert (await verified(profiled, {"text": "ORD-12"})).verdict is Verdict.FAIL
    assert (await verified(plain, {"text": "ORD-12"})).verdict is Verdict.PASS
    assert (await verified(plain, {"text": "a@b.co"})).verdict is Verdict.FAIL


async def test_standard_blocks_take_their_settings_from_the_profile() -> None:
    profile = Profile(
        "test",
        {
            pii.patterns: {"order": (r"ORD-\d+",)},
            date.rules: lambda expression, today: today if expression == "now" else None,
            normalize.steps: (str.upper,),
        },
    )
    async with running(profile=profile) as ctx:
        assert (await pii.mask(ctx, "ORD-12 a@b.co")).text == "[order] a@b.co"
        today = datetime.date(2026, 1, 1)
        assert (await date.resolve(ctx, "now", today=today)).value == today
        assert await normalize.normalize(ctx, "abc") == "ABC"
    with pytest.raises(SdkError, match="date.rules: .*: must be a function"):
        Profile("bad", {date.rules: "ko"})
    with pytest.raises(SdkError, match="normalize.steps: .*: must be a sequence of functions"):
        Profile("bad", {normalize.steps: "upper"})


def test_a_second_setting_of_a_defined_name_is_refused() -> None:
    with pytest.raises(SdkError, match=r"^sdk/profile.py: setting: 'normalize.steps' is already"):
        Setting("normalize.steps")
    with pytest.raises(SdkError, match="append: must be True or False"):
        Setting("greet.loudly", append="yes")  # type: ignore[arg-type]
    with pytest.raises(SdkError, match="normalize.steps: .*: must be a sequence of functions"):
        Profile("bad", {normalize.steps: "upper"})


async def test_an_explicit_none_takes_the_profile_value_when_none_is_the_default() -> None:
    profile = Profile("test", {date.rules: lambda expression, today: today})
    today = datetime.date(2026, 1, 1)
    async with running(profile=profile) as ctx:
        resolved = await date.resolve(ctx, "anything", today=today, rules=None)
    assert resolved.value == today


def test_a_runtime_refuses_a_profile_that_is_not_one_before_using_it() -> None:
    refused = r"^sdk/execution/config.py: profile: must be a Profile"
    with pytest.raises(SdkError, match=refused):
        Runtime.development(
            verifiers=[pii.PiiVerifier("demo.pii")],
            require=["demo.pii"],
            profile="kr",  # type: ignore[arg-type]
        )


async def test_a_runtime_with_a_profile_configures_its_verifiers() -> None:
    orders = Profile("orders", {pii.patterns: {"order": (r"ORD-\d+",)}})
    runtime = Runtime.development(
        verifiers=[pii.PiiVerifier("demo.pii")], require=["demo.pii"], profile=orders
    )
    [configured] = services_of(runtime).verifiers_for("demo.pii")
    assert (await verified(configured, {"text": "ORD-12"})).verdict is Verdict.FAIL


def test_an_output_gate_takes_the_profile_for_its_verifiers() -> None:
    orders = Profile("orders", {pii.patterns: {"order": (r"ORD-\d+",)}})
    gate = OutputGate(verifiers=[pii.PiiVerifier("demo.pii")], profile=orders)
    assert not gate.check({"text": "ORD-12"}).released
    assert OutputGate(verifiers=[pii.PiiVerifier("demo.pii")]).check({"text": "ORD-12"}).released
    with pytest.raises(SdkError, match="profile come from the given runtime"):
        OutputGate(runtime=gate.runtime, profile=orders)


def test_a_setting_held_by_a_profile_cannot_be_defined_again() -> None:
    profile = Profile("held", {Setting("held.limit", check=lambda value: None): 5})
    with pytest.raises(SdkError, match="'held.limit' is already defined"):
        Setting("held.limit")
    assert profile.settings == frozenset({"held.limit"})


def test_only_a_merge_joins_profile_names() -> None:
    with pytest.raises(SdkError, match="profile name: 'a\\+b' must be lowercase"):
        Profile("a+b", {})
    assert Profile.merge(Profile("a", {}), Profile("b", {})).name == "a+b"


class _CountingVerifier:
    """Counts how many times a profile configured it."""

    dimension_id = "count.d"
    verifier_id = "count"
    verifier_version = "1"

    def __init__(self, generation: int = 0) -> None:
        self.generation = generation

    def with_profile(self, profile: Profile) -> "_CountingVerifier":
        return _CountingVerifier(self.generation + 1)

    async def verify(self, calls: Any, subject: Any, evidence: Any) -> Verdict:
        return Verdict.PASS


def test_every_runtime_path_applies_the_profile_to_a_verifier_once() -> None:
    profile = Profile("once", {greeting: "hi"})
    development = Runtime.development(
        verifiers=[_CountingVerifier()], require=["count.d"], profile=profile
    )
    gate = OutputGate(verifiers=[_CountingVerifier()], require=["count.d"], profile=profile)
    for runtime in (development, gate.runtime):
        [configured] = services_of(runtime).verifiers_for("count.d")
        [component] = services_of(runtime).components.verifiers
        assert isinstance(configured, _CountingVerifier)
        assert isinstance(component, _CountingVerifier)
        assert (configured.generation, component.generation) == (1, 1)
