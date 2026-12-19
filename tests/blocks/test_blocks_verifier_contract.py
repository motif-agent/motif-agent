"""Every standard-block verifier refuses to pass a subject that lacks what it reads.

Verifiers are discovered by walking ``tystio.agent.blocks``, so a new verifier is
covered as soon as it exists: the contract test fails until it gets a factory in
``CASES`` below.

A subject without a field a verifier reads is a wrong candidate, so every verifier
answers FAIL for it.
"""

import importlib
import inspect
import pkgutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

import tystio.agent.blocks
from block_fakes import FakeCalls, verified
from tystio.agent.blocks.assurance import ComplianceVerifier, InjectionVerifier
from tystio.agent.blocks.calculate import CalculationVerifier
from tystio.agent.blocks.classify import AllowedLabelVerifier
from tystio.agent.blocks.date import DateVerifier
from tystio.agent.blocks.entity import MasterCodeVerifier
from tystio.agent.blocks.extract import SpanInSourceVerifier
from tystio.agent.blocks.generate import CitationVerifier, GroundingVerifier
from tystio.agent.blocks.guardrail import GuardrailVerifier, ModelCheck
from tystio.agent.blocks.output import SchemaVerifier
from tystio.agent.blocks.pii import PiiVerifier
from tystio.agent.blocks.reconcile import ReconciliationVerifier
from tystio.agent.blocks.reconcile.service import reconciled
from tystio.agent.blocks.repository.master import MasterProvider, MasterQuery, MasterRecord
from tystio.agent.blocks.repository.model import ModelProvider, ModelRequest
from tystio.agent.blocks.sql import SqlPolicy, SqlPolicyVerifier
from tystio.agent.kernel.values import json_value
from tystio.agent.sdk import Verdict

BLOCKS = tystio.agent.blocks.__name__


async def never_completes(request: ModelRequest) -> Mapping[str, Any]:
    raise AssertionError("judges are reached through the verification calls")


async def never_looks_up(query: MasterQuery) -> Sequence[MasterRecord]:
    raise AssertionError("masters are reached through the verification calls")


JUDGE = ModelProvider("judge", never_completes)
MASTER = MasterProvider("drugs", never_looks_up)
LEFT = [{"id": 1, "amount": "1.00"}, {"id": 2, "amount": "2.00"}]
RIGHT = [{"id": 1, "amount": "1.00"}, {"id": 3, "amount": "3.00"}]
RECONCILED = json_value(reconciled(LEFT, RIGHT, ("id",), None, tolerances={}))
POLICY = SqlPolicy(frozenset({"orders"}), dialect="sqlite", maximum_limit=100)


def order_of(response: Mapping[str, Any]) -> tuple[str, int]:
    return (str(response["item"]), int(response["quantity"]))


@dataclass(frozen=True)
class Case:
    """How to build one verifier and a subject it passes.

    ``reads`` are the top-level keys of ``passing`` the verifier reads; the contract
    drops each in turn. ``calls`` answer PASS-like if a judge or master is asked, so
    a verifier that does not stop at the missing field would pass.
    """

    build: Callable[[], Any]
    passing: dict[str, Any]
    reads: tuple[str, ...]
    evidence: tuple[Any, ...] = ()
    calls: Callable[[], FakeCalls] = field(default=FakeCalls)


CASES: dict[str, Case] = {
    "assurance.ComplianceVerifier": Case(
        lambda: ComplianceVerifier("c", forbidden=["guarantee"], fields=["answer"]),
        {"answer": "we try"},
        ("answer",),
    ),
    "assurance.InjectionVerifier": Case(
        lambda: InjectionVerifier("c", judge=JUDGE, fields=["text"]),
        {"text": "fine"},
        ("text",),
        calls=lambda: FakeCalls(invoked={"injected": False}),
    ),
    "calculate.CalculationVerifier": Case(
        lambda: CalculationVerifier("c"),
        {"calculation": {"expression": "a + b", "variables": {"a": 1, "b": 2}, "result": 3}},
        ("calculation",),
    ),
    "classify.AllowedLabelVerifier": Case(
        lambda: AllowedLabelVerifier("c", ["refund"]), {"label": "refund"}, ("label",)
    ),
    "date.DateVerifier": Case(lambda: DateVerifier("c"), {"date": "2026-01-02"}, ("date",)),
    "entity.MasterCodeVerifier": Case(
        lambda: MasterCodeVerifier("c", MASTER, "drug"),
        {"code": "D001"},
        ("code",),
        calls=lambda: FakeCalls(
            invoked={"records": [{"code": "D001", "name": "Tylenol"}]},
            looked_up={"records": [{"code": "D001", "name": "Tylenol"}]},
        ),
    ),
    "extract.SpanInSourceVerifier": Case(
        lambda: SpanInSourceVerifier("c"),
        {"entities": [{"text": "Seoul"}], "text": "We met in Seoul."},
        ("entities", "text"),
    ),
    "generate.CitationVerifier": Case(
        lambda: CitationVerifier("c", {"d1": "Revenue grew in Seoul."}),
        {"claims": [{"citations": [{"evidence_id": "d1", "quote": "in Seoul."}]}]},
        ("claims",),
    ),
    "generate.GroundingVerifier": Case(
        lambda: GroundingVerifier("c", JUDGE, field="text"),
        {"text": "Revenue grew."},
        ("text",),
        evidence=({"doc": "Revenue grew."},),
        calls=lambda: FakeCalls(invoked={"grounded": True}),
    ),
    "guardrail.GuardrailVerifier": Case(
        lambda: GuardrailVerifier("c", [ModelCheck("judged", JUDGE)], field="answer"),
        {"answer": "hello"},
        ("answer",),
        calls=lambda: FakeCalls(invoked={"decision": "allow", "reason_code": "ok"}),
    ),
    "output.SchemaVerifier": Case(
        lambda: SchemaVerifier("c", order_of, field="order"),
        {"order": {"item": "pen", "quantity": 2}},
        ("order",),
    ),
    "pii.PiiVerifier": Case(
        lambda: PiiVerifier("c", fields=["text"]), {"text": "hello"}, ("text",)
    ),
    "reconcile.ReconciliationVerifier": Case(
        lambda: ReconciliationVerifier("c", key="id", field="result"),
        {"result": RECONCILED},
        ("result",),
        evidence=(LEFT, RIGHT),
    ),
    "sql.SqlPolicyVerifier": Case(
        lambda: SqlPolicyVerifier("c", POLICY), {"sql": "SELECT id FROM orders LIMIT 10"}, ("sql",)
    ),
}


def is_verifier(value: object) -> bool:
    return (
        inspect.isclass(value)
        and callable(getattr(value, "verify", None))
        and "dimension_id" in inspect.signature(value).parameters
    )


def discovered_verifiers() -> list[str]:
    found: set[str] = set()
    for info in pkgutil.walk_packages(tystio.agent.blocks.__path__, f"{BLOCKS}."):
        module = importlib.import_module(info.name)
        for value in vars(module).values():
            if is_verifier(value) and value.__module__ == module.__name__:
                place = module.__name__.removeprefix(f"{BLOCKS}.").removesuffix(".verifiers")
                found.add(f"{place}.{value.__qualname__}")
    return sorted(found)


DISCOVERED = discovered_verifiers()


def without(subject: dict[str, Any], key: str) -> dict[str, Any]:
    rest = {name: value for name, value in subject.items() if name != key}
    return {**rest, f"not_{key}": subject[key]}


def missing_subjects(case: Case) -> dict[str, Any]:
    dropped = {f"{key}_missing": without(case.passing, key) for key in case.reads}
    return {**dropped, "not_a_dict": "plain text", "a_list": [case.passing], "none": None}


def case_of(name: str) -> Case:
    if name not in CASES:
        pytest.fail(f"{name}: add a factory to CASES so the missing-field contract covers it")
    return CASES[name]


def test_the_walk_finds_the_standard_verifiers_and_every_factory_names_one() -> None:
    assert len(DISCOVERED) >= len(CASES)
    assert set(CASES) <= set(DISCOVERED)


@pytest.mark.parametrize("name", DISCOVERED)
async def test_each_factory_builds_a_verifier_that_passes_a_complete_subject(name: str) -> None:
    case = case_of(name)
    result = await verified(case.build(), case.passing, case.evidence, case.calls())
    assert result.verdict is Verdict.PASS


@pytest.mark.parametrize("name", DISCOVERED)
async def test_a_verifier_never_passes_a_subject_without_what_it_reads(name: str) -> None:
    case = case_of(name)
    verdicts = {
        label: (await verified(case.build(), subject, case.evidence, case.calls())).verdict
        for label, subject in missing_subjects(case).items()
    }
    assert set(verdicts.values()) == {Verdict.FAIL}, verdicts
