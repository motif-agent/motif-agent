from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any

import pytest

from block_fakes import running, verified
from tystio.agent.blocks import json_value
from tystio.agent.blocks.calculate import CalculationVerifier, calculate
from tystio.agent.blocks.classify import AllowedLabelVerifier, Choice, Classification
from tystio.agent.blocks.date import DateVerifier, ResolvedDate
from tystio.agent.blocks.entity import Linked, MasterCodeVerifier
from tystio.agent.blocks.guardrail import GuardrailDecision, GuardrailFinding, GuardrailResult
from tystio.agent.blocks.repository.master import MasterProvider, MasterQuery, MasterRecord
from tystio.agent.blocks.repository.search import Document
from tystio.agent.blocks.state import DialogueState
from tystio.agent.sdk import Verdict


def test_json_value_turns_block_results_into_plain_json() -> None:
    document = Document("faq-1", "환불은 7일 이내", 0.9, MappingProxyType({"page": 3}))
    finding = GuardrailFinding("words", "banned", GuardrailDecision.BLOCK)
    assert json_value(document) == {
        "id": "faq-1",
        "text": "환불은 7일 이내",
        "score": 0.9,
        "metadata": {"page": 3},
    }
    assert json_value(GuardrailResult(GuardrailDecision.BLOCK, (finding,), "output")) == {
        "decision": "block",
        "findings": [{"check_id": "words", "reason_code": "banned", "decision": "block"}],
        "stage": "output",
    }
    assert json_value((Decimal("1.10"), date(2026, 1, 2), {"b", "a"})) == [
        "1.10",
        "2026-01-02",
        ["a", "b"],
    ]
    assert json_value(datetime(2026, 1, 2, 3, 4, tzinfo=UTC)) == "2026-01-02T03:04:00+00:00"
    assert json_value(DialogueState({"city": "서울"}, 2)) == {"slots": {"city": "서울"}, "turn": 2}


def test_json_value_reads_the_fields_the_paired_verifiers_expect() -> None:
    classification = Classification((Choice("배송", 0.9), Choice("환불", None)), "model")
    assert json_value(classification) == {
        "label": "배송",
        "labels": ["배송", "환불"],
        "confidence": 0.9,
        "choices": [{"name": "배송", "confidence": 0.9}, {"name": "환불", "confidence": None}],
        "decided_by": "model",
    }
    assert json_value(ResolvedDate(date(2026, 3, 1), "rules")) == {
        "date": "2026-03-01",
        "decided_by": "rules",
    }
    assert json_value(ResolvedDate(None, "model"))["date"] is None


@dataclass(frozen=True)
class Derived:
    kept: int
    computed: int = field(init=False, default=0)


class Opaque:
    pass


def test_json_value_keeps_constructor_fields_and_refuses_what_has_no_json_form() -> None:
    assert json_value(Derived(1)) == {"kept": 1}
    with pytest.raises(TypeError, match=r"kernel/values.py: value\.raw: bytes has no JSON form"):
        json_value({"raw": b"x"})
    with pytest.raises(TypeError, match="keys must be strings"):
        json_value({1: "x"})
    with pytest.raises(TypeError, match="mutually comparable"):
        json_value({1, "a"})
    with pytest.raises(TypeError, match=r"value\[0\]: Opaque has no JSON form"):
        json_value([Opaque()])


async def test_converted_results_pass_their_paired_verifiers() -> None:
    labels = AllowedLabelVerifier("intent", ["배송", "환불"])
    dates = DateVerifier("date", earliest=date(2026, 1, 1))
    picked = Classification((Choice("배송", 0.9),), "model")
    assert (await verified(labels, json_value(picked))).verdict is Verdict.PASS
    resolved = ResolvedDate(date(2026, 3, 1), "rules")
    assert (await verified(dates, json_value(resolved))).verdict is Verdict.PASS

    async with running() as ctx:
        amount = await calculate(ctx, "price * 3", variables={"price": "1.10"})
    calculation = {"expression": "price * 3", "variables": {"price": "1.10"}, "result": amount}
    checked = await verified(
        CalculationVerifier("amount"), json_value({"calculation": calculation})
    )
    assert checked.verdict is Verdict.PASS


async def test_a_converted_link_passes_the_master_code_verifier() -> None:
    async def lookup(query: MasterQuery) -> dict[str, Any]:
        return {"records": [{"code": "D1", "name": "Tylenol"}]}

    master = MasterProvider("drugs", lookup)
    linked = Linked("D1", "Tylenol", (MasterRecord("D1", "Tylenol"),))

    class Calls:
        async def invoke(self, resource: str, action: str, value: Any) -> Any:
            raise AssertionError("lookup only")

        async def lookup(self, resource: str, action: str, value: Any) -> Any:
            return await lookup(MasterQuery(value["kind"], value["mention"]))

    verifier = MasterCodeVerifier("code", master, "drug")
    assert (await verified(verifier, json_value(linked), calls=Calls())).verdict is Verdict.PASS


def test_json_value_names_the_nested_path_of_what_it_refuses() -> None:
    with pytest.raises(TypeError, match=r"value\.outer\[1\]\.kept: bytes has no JSON form"):
        json_value({"outer": [Derived(1), {"kept": b"x"}]})
    with pytest.raises(TypeError, match=r"value\.inner: keys must be strings, not int"):
        json_value({"inner": {1: "x"}})
