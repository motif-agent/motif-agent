from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any

import pytest

from app_support import TEST_PRINCIPAL, secure_kwargs
from motif.agent import App, Module, Pack
from motif.agent.app import Permission
from motif.agent.app import pack as pack_module
from motif.agent.app.pack import ENTRY_POINTS, FoundPack, find_packs, load_pack
from motif.agent.core.mediation.permission import StaticDirectory
from motif.agent.core.mediation.principal import PrincipalRef
from motif.agent.sdk import Context, ReleaseResult, SdkError
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.security.config import Protection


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
    assert (ko.group, ko.languages, ko.locales) == ("language", ("ko",), ())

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
        ({"name": "x", "group": "domain", "license": " "}, r"license: ' '"),
    ],
)
def test_pack_metadata_is_checked(arguments: dict[str, object], message: str) -> None:
    with pytest.raises(SdkError, match=message):
        Pack(**arguments)  # type: ignore[arg-type]


def test_two_packs_of_one_name_cannot_both_be_included() -> None:
    first = Pack("finance", group="domain", license="Apache-2.0")
    second = Pack("finance", group="domain")

    @first.tool(name="npv.calculate")
    async def npv(rate: str) -> str:
        return rate

    @second.tool(name="npv.calculate")
    async def other(rate: str) -> str:
        return rate

    app = development()
    app.include(first)
    with pytest.raises(SdkError, match="already included"):
        app.include(second)


def base_finance() -> tuple[Pack, Any]:
    base = Pack("finance", group="domain", license="Apache-2.0")

    @base.tool(name="npv.calculate")
    async def npv(rate: str) -> str:
        return f"npv {rate}"

    return base, npv


def test_a_pack_extends_the_pack_of_its_name_and_adds_its_own_tools() -> None:
    base, npv = base_finance()
    extended = Pack("finance", group="domain", extends=base)

    @extended.tool(name="irr.calculate")
    async def irr(flows: str) -> str:
        return f"irr {flows}"

    assert extended.extends is base and base.extends is None
    assert [d.registered.route[1:] for d in extended.declarations.tools] == [
        ("finance.npv", "calculate"),
        ("finance.irr", "calculate"),
    ]
    assert [d.registered.route[1:] for d in base.declarations.tools] == [
        ("finance.npv", "calculate")
    ]

    app = development()
    app.include(extended)
    with pytest.raises(SdkError, match="already included"):
        app.include(base)

    @app.agent
    async def both(ctx: Context) -> list[str]:
        return [await ctx.tool(npv, "5%"), await ctx.tool(irr, "-100,110")]

    assert app.run(both) == ["npv 5%", "irr -100,110"]


def test_an_extension_cannot_register_a_tool_of_its_base_again() -> None:
    base, _ = base_finance()
    extended = Pack("finance", group="domain", extends=base)
    with pytest.raises(SdkError, match="already registered"):

        @extended.tool(name="npv.calculate")
        async def npv(rate: str) -> str:
            return rate


def test_a_pack_refuses_a_second_block_of_the_same_role() -> None:
    ko = korean()

    @ko.block(role="ko.number.parse")
    async def parse(ctx: Context, text: str) -> int:
        return len(text)

    with pytest.raises(SdkError, match="block role 'ko.number.parse' is already registered"):

        @ko.block(role="ko.number.parse")
        async def again(ctx: Context, text: str) -> int:
            return 0

    assert ko.declarations.blocks == [parse]


def test_an_app_refuses_a_block_role_that_an_included_pack_already_has() -> None:
    ko = korean()
    other = Module("other")

    @ko.block(role="ko.number.parse")
    async def parse(ctx: Context, text: str) -> int:
        return len(text)

    @other.block(role="ko.number.parse")
    async def shadow(ctx: Context, text: str) -> int:
        return 0

    app = development()
    app.include(ko)
    with pytest.raises(SdkError, match="include 'other': block role 'ko.number.parse'"):
        app.include(other)


def test_a_pack_that_another_extends_takes_no_more_registrations() -> None:
    base, _ = base_finance()
    Pack("finance", group="domain", extends=base)
    with pytest.raises(SdkError, match="finance: tool: this pack is already extended"):

        @base.tool(name="irr.calculate")
        async def irr(flows: str) -> str:
            return flows

    with pytest.raises(SdkError, match="finance: block: this pack is already extended"):

        @base.block(role="finance.npv.calculate")
        async def npv(ctx: Context) -> str:
            return ""

    assert [d.registered.route[1:] for d in base.declarations.tools] == [
        ("finance.npv", "calculate")
    ]


@pytest.mark.parametrize(
    ("name", "group", "base", "message"),
    [
        ("loan", "domain", "base", "a pack extends the pack of its own name"),
        ("finance", "format", "base", "must keep the group 'domain'"),
        ("finance", "domain", "module", "is not a Pack"),
    ],
)
def test_an_extension_keeps_the_name_and_group_of_its_base(
    name: str, group: str, base: str, message: str
) -> None:
    extends = base_finance()[0] if base == "base" else Module("finance")
    with pytest.raises(SdkError, match=message):
        Pack(name, group=group, extends=extends)  # type: ignore[arg-type]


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


def test_a_refused_extension_leaves_the_base_open() -> None:
    base, _ = base_finance()
    with pytest.raises(SdkError, match="languages"):
        Pack("finance", group="domain", extends=base, languages=["EN"])

    @base.tool(name="irr.calculate")
    async def irr(flows: str) -> str:
        return flows

    assert len(base.declarations.tools) == 2


def installed_packs() -> list[Pack]:
    packs = [load_pack(found) for found in find_packs()]
    if not packs:
        pytest.skip("no pack is installed")
    return packs


def test_every_installed_pack_tool_declares_how_its_effects_are_told_apart() -> None:
    unkeyed = [
        declaration.label
        for pack in installed_packs()
        for declaration in pack.declarations.tools
        if not declaration.keyed
    ]
    assert unkeyed == []


def test_every_installed_pack_joins_a_secure_app_and_its_calls_leave_no_journal_records(
    tmp_path: Path,
) -> None:
    packs = installed_packs()
    tools = {
        ".".join(d.registered.route[1:]): d.registered for p in packs for d in p.declarations.tools
    }
    permissions = tuple(permission for pack in packs for permission in pack.permissions())
    assert {f"{p.resource}.{p.action}" for p in permissions} == set(tools)
    arguments = secure_kwargs(tmp_path, permissions=permissions)
    journal = arguments["journal"]
    app = App.secure(**arguments, summary=False)
    for pack in packs:
        app.include(pack)
    parse = tools.get("en.number.parse")
    if parse is None:
        pytest.skip("the en pack is not installed")

    reached: list[frozenset[str]] = []

    @app.agent
    async def read(ctx: Context) -> ReleaseResult:
        value = await ctx.tool(parse, "three")
        reached.append(ctx.effects_reached)
        return await ctx.release(value)

    report = app.runtime.security_report()
    assert report.granted_permissions == frozenset(permissions)
    detail = report.state_of(Protection.PERMISSION_POLICY).detail
    assert f"grants {len(set(permissions))} routes in all" in detail
    released = app.run(read, principal=TEST_PRINCIPAL)
    assert released.value["value"] == "3"
    [effects] = reached
    assert len(effects) == 1
    assert all(journal.state_of(effect_id) is None for effect_id in effects)


def test_a_pack_lists_the_permissions_its_tools_need() -> None:
    ko = korean()

    @ko.tool(name="number.parse", key_scope="call")
    async def parse(text: str) -> int:
        return 3

    @ko.tool(name="number.format", key_scope="call")
    async def format_(number: int) -> str:
        return "삼"

    both = (Permission("ko.number", "parse"), Permission("ko.number", "format"))
    assert ko.permissions() == both
    assert ko.permissions("number.format", "ko.number.format") == both[1:]
    with pytest.raises(SdkError, match="'number.read' is not a tool of this pack"):
        ko.permissions("number.read")


def test_a_static_directory_lists_what_it_grants_in_every_tenant() -> None:
    first, second = Permission("a", "read"), Permission("b", "write")
    alice = PrincipalRef("user", "alice")
    assert StaticDirectory({alice: frozenset({first})}).granted() == {first}
    tenants = {"t1": {alice: frozenset({first})}, "t2": {alice: frozenset({second})}}
    assert StaticDirectory(tenants=tenants).granted() == {first, second}
    assert StaticDirectory().granted() == frozenset()
