from importlib.metadata import EntryPoint

import pytest

from motif.agent import App, Module, Pack
from motif.agent.app import pack as pack_module
from motif.agent.app.pack import ENTRY_POINTS, FoundPack, find_packs, load_pack
from motif.agent.sdk import Context, SdkError
from motif.agent.sdk.agents.nodes import node_spec_of


def development() -> App:
    return App.development(audit=None, banner=False, summary=False)


def korean() -> Pack:
    return Pack("ko", group="language", languages=["ko"], license="Apache-2.0")


def test_a_pack_tool_is_routed_as_pack_subject_and_verb() -> None:
    ko = korean()

    @ko.tool(name="number.parse")
    async def parse(text: str) -> int:
        return {"삼": 3}[text]

    spec = node_spec_of(parse)
    assert spec is not None and spec.route is not None
    assert spec.route[1:] == ("ko.number", "parse")
    assert isinstance(ko, Module)
    assert (ko.group, ko.languages, ko.locales, ko.distribution) == (
        "language",
        ("ko",),
        (),
        "public",
    )

    app = development()
    app.include(ko)

    @app.agent
    async def read(ctx: Context) -> int:
        return await ctx.tool(parse, "삼")

    assert app.run(read) == 3


def test_a_pack_block_records_its_canonical_name_as_role() -> None:
    ko = korean()

    @ko.block(role="ko.number.parse")
    async def parse(ctx: Context, text: str) -> int:
        return len(text)

    spec = node_spec_of(parse)
    assert spec is not None and spec.role == "ko.number.parse"
    assert ko.declarations.blocks == [parse]


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("number.parse_text", r"'parse_text' must be lowercase letters and digits"),
        ("number.calc", r"'calc' is not an approved verb"),
        ("number.date.parse", r"must be 'ko.<subject>.<verb>'"),
    ],
)
def test_a_tool_outside_the_naming_grammar_is_refused(name: str, message: str) -> None:
    ko = korean()
    with pytest.raises(SdkError, match=message):

        @ko.tool(name=name)
        async def parse(text: str) -> str:
            return text


def test_an_unnamed_tool_is_refused() -> None:
    ko = korean()
    with pytest.raises(SdkError, match=r"give name='<subject>.<verb>' \(got ko.parse.call\)"):

        @ko.tool
        async def parse(text: str) -> str:
            return text


def test_a_block_without_a_canonical_role_is_refused() -> None:
    ko = korean()
    with pytest.raises(SdkError, match=r"block: give role='ko.<subject>.<verb>'"):

        @ko.block
        async def parse(ctx: Context, text: str) -> str:
            return text

    with pytest.raises(SdkError, match=r"'zh.number.parse' must be 'ko.<subject>.<verb>'"):

        @ko.block(role="zh.number.parse")
        async def other(ctx: Context, text: str) -> str:
            return text


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"name": "my_pack", "group": "domain"}, r"pack: 'my_pack'"),
        ({"name": "pii", "group": "governance"}, r"'pii' is the name of a standard block"),
        ({"name": "classify", "group": "domain"}, r"'classify' is the name of a standard block"),
        ({"name": "finance", "group": "capability"}, r"group: 'capability' must be one of"),
        ({"name": "kr", "group": "locale", "locales": ["kr"]}, r"'kr' is not a two-letter"),
        ({"name": "ko", "group": "language", "languages": ["KO"]}, r"'KO' is not a two-letter"),
        ({"name": "x", "group": "domain", "distribution": "pro"}, r"distribution: 'pro'"),
        ({"name": "x", "group": "domain", "license": " "}, r"license: ' '"),
    ],
)
def test_pack_metadata_is_checked(arguments: dict[str, object], message: str) -> None:
    with pytest.raises(SdkError, match=message):
        Pack(**arguments)  # type: ignore[arg-type]


def test_a_public_and_a_private_pack_cannot_register_one_canonical_name() -> None:
    public = Pack("finance", group="domain", license="Apache-2.0")
    private = Pack("finance", group="domain", distribution="private")

    @public.tool(name="npv.calculate")
    async def npv(rate: str) -> str:
        return rate

    @private.tool(name="npv.calculate")
    async def other(rate: str) -> str:
        return rate

    app = development()
    app.include(public)
    with pytest.raises(SdkError, match="already included"):
        app.include(private)


SHIPPED = Pack("ko", group="language", languages=["ko"], license="Apache-2.0")
MISNAMED = Pack("zh", group="language", languages=["zh"])
NOT_A_PACK = Module("ko")


def installed(monkeypatch: pytest.MonkeyPatch, **targets: str) -> None:
    points = tuple(EntryPoint(name, target, ENTRY_POINTS) for name, target in targets.items())
    monkeypatch.setattr(pack_module, "entry_points", lambda group: points)


def test_installed_packs_are_listed_without_being_imported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed(monkeypatch, zh="nowhere_at_all:pack", ko="test_app_packs:SHIPPED")
    found = find_packs()
    assert [(pack.name, pack.target, pack.distribution) for pack in found] == [
        ("ko", "test_app_packs:SHIPPED", None),
        ("zh", "nowhere_at_all:pack", None),
    ]
    assert load_pack(found[0]) is SHIPPED


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("test_app_packs:MISNAMED", r"is the pack 'zh', not the one its entry point names"),
        ("test_app_packs:NOT_A_PACK", r"test_app_packs:NOT_A_PACK is not a Pack"),
    ],
)
def test_a_pack_must_be_the_one_its_entry_point_names(target: str, message: str) -> None:
    with pytest.raises(SdkError, match=message):
        load_pack(FoundPack("ko", target, None))
