from collections.abc import Callable
from typing import Any

import pytest

from block_fakes import running
from tystio.agent.blocks import pii
from tystio.agent.blocks.assurance import ComplianceVerifier, InjectionVerifier
from tystio.agent.blocks.classify import AllowedLabelVerifier, Choice, Classification, classify
from tystio.agent.blocks.extract import extract
from tystio.agent.blocks.pii import PiiVerifier
from tystio.agent.blocks.reconcile import ReconciliationVerifier
from tystio.agent.blocks.route import route
from tystio.agent.blocks.state import DialogueState, track

ONE_STRING = "not one string"


@pytest.mark.parametrize(
    "build",
    [
        lambda: PiiVerifier("d", fields="email"),
        lambda: ComplianceVerifier("d", forbidden=["x"], fields="body"),
        lambda: InjectionVerifier("d", patterns=["x"], fields="body"),
        lambda: ReconciliationVerifier("d", key="id", fields="amount"),
        lambda: AllowedLabelVerifier("d", "refund"),
    ],
)
def test_a_verifier_refuses_one_string_where_it_takes_names(build: Callable[[], Any]) -> None:
    with pytest.raises(ValueError, match=ONE_STRING):
        build()


async def test_a_pattern_table_refuses_one_string_as_the_patterns_of_a_name() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=f"patterns.name: must be .*{ONE_STRING}"):
            await pii.mask(ctx, "Kim and Lee", patterns={"name": "Kim"})
        with pytest.raises(ValueError, match=f"patterns.order: must be .*{ONE_STRING}"):
            await extract(ctx, "A-1", ["order"], patterns={"order": "A-1"})
        with pytest.raises(ValueError, match=f"rules.refund: must be .*{ONE_STRING}"):
            await classify(ctx, "refund", ["refund"], rules={"refund": "refund"})


async def test_slot_tracking_refuses_one_string_as_known_or_cleared_slots() -> None:
    state = DialogueState({"ab": 1})
    async with running() as ctx:
        with pytest.raises(ValueError, match=f"known: must be .*{ONE_STRING}"):
            await track(ctx, state, {"a": 1}, known="ab")
        with pytest.raises(ValueError, match=f"clear: must be .*{ONE_STRING}"):
            await track(ctx, state, {}, clear="ab")


async def test_route_refuses_one_string_as_its_destinations() -> None:
    classification = Classification((Choice("refund", 0.9),), "model")
    async with running() as ctx:
        with pytest.raises(ValueError, match=f"destinations: must be .*{ONE_STRING}"):
            await route(ctx, classification, {"refund": "a"}, fallback="b", destinations="ab")
