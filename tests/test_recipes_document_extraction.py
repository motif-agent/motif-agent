import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from block_fakes import running, scripted
from motif.agent.blocks.extract import EntityType, ExtractionInvalid, SpanInSourceVerifier
from motif.agent.blocks.parse_document import ParsedDocument, ParsedPage
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.blocks.repository.search import Document
from motif.agent.recipes.document_extraction import FieldValue, extract_document
from motif.agent.sdk import Context, ReleaseDecision, ReleaseResult, Runtime, agent

INVOICE = EntityType("invoice", "invoice number", patterns=(r"INV-\d{4}",))
TOTAL = EntityType("total", "amount due", patterns=(r"\d[\d,]*\.\d{2} USD",))
EMAIL = EntityType("email", patterns=(r"[\w.]+@[\w.]+\.\w+",))
CONTRACT = ParsedDocument(
    "digest",
    (
        ParsedPage(1, "Contract between ACME Corp and Globex Ltd.\nSigned 2026-01-15."),
        ParsedPage(2, "The supplier is ACME Corp. Payment within 30 days."),
    ),
)


def finding(*mentions: tuple[str, str]) -> ModelProvider:
    """A model that finds the given (type, text) pairs when they occur in the shown text."""

    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        return {
            "entities": [
                {"type": kind, "text": text} for kind, text in mentions if text in request.input
            ]
        }

    return ModelProvider("reader", complete)


async def test_patterns_find_values_across_chunks_with_offsets_in_the_whole_text() -> None:
    text = ("filler " * 30) + "Invoice INV-0042 total 1,200.00 USD. " + ("more " * 40)
    async with running() as ctx:
        fields = await extract_document(ctx, text, [INVOICE, TOTAL], chunk_size=60, overlap=20)
    assert fields.complete
    assert fields.text_of("invoice") == "INV-0042"
    assert fields.text_of("total") == "1,200.00 USD"
    for found in fields.found:
        assert text[found.start : found.end] == found.text
        assert found.evidence_id == "document"
    assert len(fields.found) == 2


async def test_released_spans_are_checked_against_the_document_given_as_evidence() -> None:
    text = "Invoice INV-0042 total 1,200.00 USD"

    @agent(requires=["fields.in_source"])
    async def read(ctx: Context, forge: bool) -> ReleaseResult:
        fields = await extract_document(ctx, text, [INVOICE, TOTAL])
        value = fields.value
        if forge:
            value["entities"][1]["text"] = "9,999.00 USD"
        return await ctx.release(value, evidence=fields.evidence)

    runtime = Runtime.development(
        agents=[read], verifiers=[SpanInSourceVerifier("fields.in_source", source_field=None)]
    )
    async with runtime.run("honest") as ctx:
        honest = await read(ctx, False)
    async with runtime.run("forged") as ctx:
        forged = await read(ctx, True)
    assert honest.decision is ReleaseDecision.RELEASE
    assert forged.decision is ReleaseDecision.BLOCK
    assert [d.code for d in forged.diagnostics] == ["span_not_in_source"]


async def test_pages_keep_their_own_evidence_ids_and_offsets() -> None:
    reader = finding(("party", "ACME Corp"), ("party", "Globex Ltd"), ("date", "2026-01-15"))
    async with running(reader) as ctx:
        fields = await extract_document(
            ctx,
            CONTRACT,
            ["party", "date"],
            model=reader,
            multiple=["party"],
            document_id="contract",
        )
    assert fields.values == {"party": ("ACME Corp", "Globex Ltd"), "date": ("2026-01-15",)}
    pages = {source.id: source.text for source in fields.sources}
    assert list(pages) == ["contract#page-1", "contract#page-2"]
    for found in fields.found:
        assert pages[found.evidence_id][found.start : found.end] == found.text
    assert [(f.text, f.evidence_id) for f in fields.found if f.field == "party"] == [
        ("ACME Corp", "contract#page-1"),
        ("Globex Ltd", "contract#page-1"),
        ("ACME Corp", "contract#page-2"),
    ]
    assert fields.complete and fields.text_of("party") is None


async def test_differing_values_for_a_single_field_are_conflicts_not_guesses() -> None:
    text = "Total 1,200.00 USD. Correction: total 1,250.00 USD. Again 1,200.00  USD."
    async with running() as ctx:
        fields = await extract_document(ctx, text, [TOTAL])
    assert fields.conflicting == ("total",)
    assert fields.text_of("total") is None
    assert fields.values["total"] == ("1,200.00 USD", "1,250.00 USD")
    assert not fields.complete


async def test_the_same_value_written_twice_is_one_value() -> None:
    async with running() as ctx:
        fields = await extract_document(ctx, "INV-0042 ... INV-0042", [INVOICE])
    assert fields.values == {"invoice": ("INV-0042",)} and not fields.conflicting
    assert len(fields.found) == 2


async def test_missing_required_fields_are_listed_and_optional_ones_are_not() -> None:
    async with running() as ctx:
        fields = await extract_document(
            ctx, "Invoice INV-0042", [INVOICE, TOTAL, EMAIL], required=["invoice", "total"]
        )
    assert fields.missing == ("total",)
    assert fields.text_of("email") is None
    with pytest.raises(KeyError, match="'phone' is not one of the fields"):
        fields.text_of("phone")


async def test_an_empty_document_asks_nothing_and_misses_everything() -> None:
    reader = scripted({"entities": []}, name="reader")
    async with running(reader.provider) as ctx:
        fields = await extract_document(ctx, "", ["party"], model=reader.provider)
    assert fields.missing == ("party",) and reader.calls == 0


async def test_a_model_value_that_is_not_in_the_text_is_retried_then_refused() -> None:
    reader = scripted({"entities": [{"type": "party", "text": "Initech"}]}, name="reader")
    async with running(reader.provider) as ctx:
        with pytest.raises(ExtractionInvalid, match="not in the source"):
            await extract_document(ctx, "ACME Corp", ["party"], model=reader.provider)
    assert reader.calls == 2


async def test_chunks_are_read_with_bounded_concurrency() -> None:
    in_flight = 0
    peak = 0

    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.005)
        in_flight -= 1
        return {"entities": []}

    reader = ModelProvider("reader", complete)
    text = "word " * 2000
    async with running(reader) as ctx:
        await extract_document(
            ctx, text, ["party"], model=reader, chunk_size=500, overlap=0, concurrency=3
        )
    assert peak == 3


async def test_a_large_document_with_patterns_needs_no_model_and_finds_every_value() -> None:
    blocks = [f"Line {n}: invoice INV-{n:04d} was paid." for n in range(5000)]
    text = "\n".join(blocks)
    async with running() as ctx:
        fields = await extract_document(ctx, text, [INVOICE], multiple=["invoice"])
    assert len(fields.values["invoice"]) == 5000
    assert all(text[f.start : f.end] == f.text for f in fields.found)


async def test_a_search_document_keeps_its_id_as_evidence() -> None:
    document = Document("faq-7", "Reach us at help@example.com")
    async with running() as ctx:
        fields = await extract_document(ctx, document, [EMAIL])
    assert fields.found == (FieldValue("email", "help@example.com", "faq-7", 12, 28, "patterns"),)
    assert fields.evidence == ({"faq-7": document.text},)


@pytest.mark.parametrize(
    ("fields", "options", "message"),
    [
        ([], {}, "fields: give at least one field and unique names"),
        ([INVOICE, INVOICE], {}, "fields: give at least one field and unique names"),
        ([INVOICE], {"required": ["total"]}, "required: must name fields from fields"),
        ([INVOICE], {"multiple": "invoice"}, "multiple: must name fields from fields"),
        (["party"], {}, "model: give a model, or patterns on the fields"),
        ([INVOICE], {"concurrency": 0}, "concurrency: must be at least 1"),
    ],
)
async def test_inconsistent_arguments_are_refused_before_any_work(
    fields: list[Any], options: dict[str, Any], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await extract_document(ctx, "INV-0001", fields, **options)


async def test_field_errors_name_the_recipe() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=r"recipes/document_extraction.py: fields: must be"):
            await extract_document(ctx, "INV-0001", "invoice")
