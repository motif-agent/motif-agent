from collections.abc import Mapping
from typing import Any, cast

import pytest

from block_fakes import FakeCalls, codes, running, verified
from tystio.agent.blocks import entity
from tystio.agent.blocks.entity import Linked, MasterCodeVerifier
from tystio.agent.blocks.repository.master import (
    MASTER_ACTION,
    MasterProvider,
    MasterQuery,
    MasterRecord,
    MasterResponseInvalid,
)
from tystio.agent.sdk import ReleaseDecision, Verdict, agent


class Master:
    def __init__(self, *records: dict[str, Any], response: Any = None) -> None:
        self.response = {"records": list(records)} if response is None else response
        self.queries: list[MasterQuery] = []

    async def lookup(self, query: MasterQuery) -> Mapping[str, Any]:
        self.queries.append(query)
        return cast(Mapping[str, Any], self.response)

    def provider(self) -> MasterProvider:
        return MasterProvider("drugs", self.lookup)


TYLENOL = {"code": "D001", "name": "Tylenol", "score": 0.92}
TYLOX = {"code": "D002", "name": "Tylox", "score": 0.41}


async def test_entity_link_links_a_single_candidate() -> None:
    master = Master(TYLENOL)
    provider = master.provider()
    async with running(provider) as ctx:
        linked = await entity.link(
            ctx, "타이레놀", "drug", master=provider, parameters={"region": "kr"}
        )
    assert linked == Linked("D001", "Tylenol", (MasterRecord("D001", "Tylenol", 0.92),))
    assert master.queries == [MasterQuery("drug", "타이레놀", {"region": "kr"})]


async def test_entity_link_leaves_ambiguous_or_empty_results_unlinked() -> None:
    ambiguous = Master(TYLENOL, TYLOX).provider()
    empty = Master().provider()
    async with running(ambiguous) as ctx:
        both = await entity.link(ctx, "tyl", "drug", master=ambiguous)
    async with running(empty) as ctx:
        nothing = await entity.link(ctx, "tyl", "drug", master=empty)
    assert (both.code, both.name, len(both.candidates)) == (None, None, 2)
    assert nothing == Linked(None, None, ())


async def test_entity_link_links_aliases_that_share_one_code() -> None:
    alias = {"code": "D001", "name": "Acetaminophen", "score": 0.88}
    provider = Master(TYLENOL, alias).provider()
    async with running(provider) as ctx:
        linked = await entity.link(ctx, "타이레놀", "drug", master=provider)
    assert (linked.code, linked.name) == ("D001", "Tylenol")
    assert [record.name for record in linked.candidates] == ["Tylenol", "Acetaminophen"]


async def test_entity_link_minimum_score_narrows_the_candidates() -> None:
    provider = Master(TYLENOL, TYLOX).provider()
    async with running(provider) as ctx:
        linked = await entity.link(ctx, "tyl", "drug", master=provider, minimum_score=0.5)
        none_left = await entity.link(ctx, "tyl", "drug", master=provider, minimum_score=0.95)
        edge = await entity.link(ctx, "tyl", "drug", master=provider, minimum_score=0.41)
    assert linked.code == "D001"
    assert linked.candidates == (MasterRecord("D001", "Tylenol", 0.92),)
    assert none_left == Linked(None, None, ())
    assert edge.code is None and len(edge.candidates) == 2


async def test_entity_link_minimum_score_needs_scored_records() -> None:
    provider = Master({"code": "D001", "name": "Tylenol"}).provider()
    async with running(provider) as ctx:
        assert (await entity.link(ctx, "t", "drug", master=provider)).code == "D001"
        with pytest.raises(MasterResponseInvalid, match="minimum_score needs a score"):
            await entity.link(ctx, "t", "drug", master=provider, minimum_score=0.1)


@pytest.mark.parametrize(
    ("mention", "kind", "message"),
    [
        (" ", "drug", "mention: must be a non-empty string"),
        ("x", "", "kind: must be a non-empty string"),
    ],
)
async def test_entity_link_validates_mention_and_kind(
    mention: str, kind: str, message: str
) -> None:
    master = Master(TYLENOL)
    provider = master.provider()
    async with running(provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await entity.link(ctx, mention, kind, master=provider)
    assert master.queries == []


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ("D001", "must be a JSON object"),
        ({"rows": []}, "'records' must be a list"),
        ({"records": ["D001"]}, "record: must be a JSON object"),
        ({"records": [{"code": "", "name": "x"}]}, "code: must be a non-empty string"),
        ({"records": [{"code": "D1", "name": 1}]}, "name: must be a string"),
        ({"records": [{"code": "D1", "name": "x", "score": "0.5"}]}, "score: must be a number"),
    ],
)
async def test_entity_link_refuses_a_malformed_master_response(response: Any, message: str) -> None:
    provider = Master(response=response).provider()
    async with running(provider) as ctx:
        with pytest.raises(MasterResponseInvalid, match=message):
            await entity.link(ctx, "t", "drug", master=provider)


async def test_master_code_verifier_checks_the_code_exactly() -> None:
    provider = Master().provider()
    verifier = MasterCodeVerifier("blocks.code", provider, "drug", field="drug.code")
    known = FakeCalls(looked_up={"records": [TYLENOL]})
    result = await verified(verifier, {"drug": {"code": "D001"}}, calls=known)
    assert result.verdict is Verdict.PASS
    assert known.asked == [
        (
            "lookup",
            "drugs",
            MASTER_ACTION,
            {"kind": "drug", "mention": "D001", "parameters": {"exact": True}},
        )
    ]


@pytest.mark.parametrize(
    ("subject", "answer", "verdict", "expected_codes"),
    [
        ({"code": "D999"}, {"records": [TYLENOL]}, Verdict.FAIL, ("code_not_in_master",)),
        ({"code": "D001"}, {"records": []}, Verdict.FAIL, ("code_not_in_master",)),
        ({"code": ""}, {"records": [TYLENOL]}, Verdict.FAIL, ("code_missing",)),
        ({"code": 1}, {"records": [TYLENOL]}, Verdict.FAIL, ("code_missing",)),
        ({"name": "x"}, {"records": [TYLENOL]}, Verdict.FAIL, ("code_missing",)),
        ({"code": "D001"}, {"rows": []}, Verdict.UNKNOWN, ()),
        ({"code": "D001"}, "garbage", Verdict.UNKNOWN, ()),
    ],
)
async def test_master_code_verifier_fail_and_unknown_cases(
    subject: Any, answer: Any, verdict: Verdict, expected_codes: tuple[str, ...]
) -> None:
    verifier = MasterCodeVerifier("blocks.code", Master().provider(), "drug")
    result = await verified(verifier, subject, calls=FakeCalls(looked_up=answer))
    assert result.verdict is verdict
    assert codes(result) == expected_codes


async def test_entity_link_and_master_code_verifier_gate_a_release() -> None:
    master = Master(TYLENOL)
    provider = master.provider()

    @agent(requires=["blocks.code"])
    async def linker(ctx: Any, mention: str, fallback: str) -> Any:
        linked = await entity.link(ctx, mention, "drug", master=provider)
        return await ctx.release({"code": linked.code or fallback})

    verifier = MasterCodeVerifier("blocks.code", provider, "drug")
    async with running(provider, agents=[linker], verifiers=[verifier]) as ctx:
        released = await linker(ctx, "타이레놀", "unused")
    assert released.decision is ReleaseDecision.RELEASE
    assert [query.parameters for query in master.queries] == [{}, {"exact": True}]

    empty = Master()
    unknown = empty.provider()

    @agent(requires=["blocks.code"])
    async def guesser(ctx: Any) -> Any:
        linked = await entity.link(ctx, "x", "drug", master=unknown)
        return await ctx.release({"code": linked.code or "D404"})

    gate = MasterCodeVerifier("blocks.code", unknown, "drug")
    async with running(unknown, agents=[guesser], verifiers=[gate]) as ctx:
        withheld = await guesser(ctx)
    assert withheld.decision is not ReleaseDecision.RELEASE
    assert withheld.content is None
