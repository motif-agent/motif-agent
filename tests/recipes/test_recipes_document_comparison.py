from typing import Any

import pytest

from block_fakes import running
from tystio.agent.blocks.extract import EntityType, SpanInSourceVerifier
from tystio.agent.recipes.document_comparison import FieldComparison, compare_documents
from tystio.agent.sdk import Context, ReleaseDecision, ReleaseResult, Runtime, agent

RATE = EntityType("rate", patterns=[r"\d+(?:\.\d+)?%"])
TERM = EntityType("term", patterns=[r"\d+ months"])
COURT = EntityType("court", patterns=[r"courts of \w+"])
PARTY = EntityType("party", patterns=[r"(?:ACME|Globex)\s+\w+"])
DRAFT = "ACME Corp lends at 4.5% for 12 months. Disputes go to the courts of Seoul."
SIGNED = "ACME Corp  lends at 5% for 12 months. Globex Ltd guarantees the loan."


async def test_fields_are_compared_after_reading_both_documents() -> None:
    async with running() as ctx:
        compared = await compare_documents(
            ctx, DRAFT, SIGNED, [RATE, TERM, COURT, PARTY], multiple=["party"]
        )
    assert compared.fields == (
        FieldComparison("rate", "different", ("4.5%",), ("5%",)),
        FieldComparison("term", "same", ("12 months",), ("12 months",)),
        FieldComparison("court", "only_left", ("courts of Seoul",), ()),
        FieldComparison("party", "different", ("ACME Corp",), ("ACME Corp", "Globex Ltd")),
    )
    assert [field.field for field in compared.differences] == ["rate", "court", "party"]


async def test_a_field_in_neither_document_is_missing_and_spacing_does_not_count() -> None:
    async with running() as ctx:
        compared = await compare_documents(ctx, "ACME Corp", "ACME   Corp", [PARTY, RATE])
    assert [field.status for field in compared.fields] == ["same", "missing"]


async def test_the_comparison_is_released_with_both_documents_as_evidence() -> None:
    @agent(requires=["comparison.in_source"])
    async def compare(ctx: Context) -> ReleaseResult:
        compared = await compare_documents(ctx, DRAFT, SIGNED, [RATE, TERM])
        return await ctx.release(compared.value, evidence=compared.evidence)

    runtime = Runtime.development(
        agents=[compare],
        verifiers=[SpanInSourceVerifier("comparison.in_source", source_field=None)],
    )
    async with runtime.run("compare") as ctx:
        result = await compare(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert {entity["evidence_id"] for entity in result.value["entities"]} == {"left", "right"}


@pytest.mark.parametrize(
    ("fields", "options", "message"),
    [
        ("rate", {}, "fields: must be a sequence of fields"),
        ([RATE], {"left_id": "same", "right_id": "same"}, "left_id: must differ from right_id"),
    ],
)
async def test_inconsistent_arguments_are_refused(
    fields: Any, options: dict[str, Any], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await compare_documents(ctx, DRAFT, SIGNED, fields, **options)
