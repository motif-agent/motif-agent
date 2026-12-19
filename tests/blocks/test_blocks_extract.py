from typing import Any

import pytest

from block_fakes import codes, plain, running, scripted, verified
from tystio.agent.blocks.common import MAX_TEXT_CHARS
from tystio.agent.blocks.extract import (
    Entity,
    EntityType,
    Extraction,
    ExtractionInvalid,
    SpanInSourceVerifier,
    extract,
)
from tystio.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.sdk import Verdict

TEXT = "Call 010-1234-5678 or mail kim@example.com, then 010-9999-0000."
TYPES = (EntityType("phone", "mobile number"), EntityType("email"))
PATTERNS = {"phone": [r"010-\d{4}-\d{4}"], "email": [r"[\w.]+@[\w.]+\w"]}


async def test_extract_by_patterns_finds_every_match_in_reading_order() -> None:
    async with running() as ctx:
        found = await extract(ctx, TEXT, TYPES, patterns=PATTERNS)
    assert found.entities == (
        Entity("phone", "010-1234-5678", 5, 18, None, "patterns"),
        Entity("email", "kim@example.com", 27, 42, None, "patterns"),
        Entity("phone", "010-9999-0000", 49, 62, None, "patterns"),
    )
    assert [entity.text for entity in found.of("PHONE")] == ["010-1234-5678", "010-9999-0000"]
    assert found.first("email") == found.entities[1]
    assert found.first("address") is None


async def test_extract_by_patterns_skips_empty_matches_and_duplicates() -> None:
    patterns = {"phone": [r"\d*", r"010-\d{4}-\d{4}", r"010-1234-5678"]}
    async with running() as ctx:
        found = await extract(ctx, TEXT, TYPES, patterns=patterns)
    texts = [entity.text for entity in found.of("phone")]
    assert "" not in texts
    assert texts.count("010-1234-5678") == 1


async def test_extract_by_model_reads_spans_and_locates_unpositioned_text() -> None:
    model = scripted(
        {
            "entities": [
                {"type": "Email", "text": "kim@example.com", "start": 27, "end": 42},
                {"type": "phone", "text": "010-1234-5678", "confidence": 0.8},
            ]
        }
    )
    async with running(model.provider) as ctx:
        found = await extract(ctx, TEXT, TYPES, model=model.provider, prompt="find them")
    assert found == Extraction(
        (
            Entity("phone", "010-1234-5678", 5, 18, 0.8, "model"),
            Entity("email", "kim@example.com", 27, 42, None, "model"),
        )
    )
    assert plain(model.requests) == [
        ModelRequest(
            "find them",
            TEXT,
            {
                "types": [
                    {"name": "phone", "description": "mobile number"},
                    {"name": "email", "description": ""},
                ]
            },
        )
    ]


async def test_extract_by_model_places_repeated_unpositioned_mentions_on_each_occurrence() -> None:
    text = "서울에서 출발해 부산을 거쳐 서울로 돌아온다"
    model = scripted(
        {
            "entities": [
                {"type": "city", "text": "서울"},
                {"type": "city", "text": "부산"},
                {"type": "city", "text": "서울"},
            ]
        }
    )
    async with running(model.provider) as ctx:
        found = await extract(ctx, text, (EntityType("city"),), model=model.provider)
    assert [(entity.text, entity.start, entity.end) for entity in found.entities] == [
        ("서울", 0, 2),
        ("부산", 9, 11),
        ("서울", 16, 18),
    ]


async def test_extract_by_model_skips_positions_already_claimed_and_merges_extra_mentions() -> None:
    text = "서울 서울"
    model = scripted(
        {
            "entities": [
                {"type": "city", "text": "서울"},
                {"type": "city", "text": "서울", "start": 0, "end": 2},
                {"type": "city", "text": "서울"},
                {"type": "city", "text": "서울"},
            ]
        }
    )
    async with running(model.provider) as ctx:
        found = await extract(ctx, text, (EntityType("city"),), model=model.provider)
    assert [(entity.start, entity.end) for entity in found.entities] == [(0, 2), (3, 5)]


async def test_extract_combines_patterns_and_model_and_prefers_the_first_finding() -> None:
    model = scripted(
        {
            "entities": [
                {"type": "phone", "text": "010-1234-5678", "start": 5, "end": 18},
                {"type": "email", "text": "kim@example.com", "confidence": 1},
            ]
        }
    )
    async with running(model.provider) as ctx:
        found = await extract(
            ctx, TEXT, TYPES, patterns={"phone": [r"010-\d{4}-\d{4}"]}, model=model.provider
        )
    assert [(entity.text, entity.found_by) for entity in found.entities] == [
        ("010-1234-5678", "patterns"),
        ("kim@example.com", "model"),
        ("010-9999-0000", "patterns"),
    ]
    assert model.requests[0].instruction.startswith("Find every entity")


@pytest.mark.parametrize(
    "bad",
    [
        {"items": []},
        {"entities": {"type": "phone"}},
        {"entities": [{"type": "address", "text": "Seoul"}]},
        {"entities": [{"type": 3, "text": "Seoul"}]},
        {"entities": ["phone"]},
        {"entities": [{"type": "phone", "text": ""}]},
        {"entities": [{"type": "phone", "text": "010-0000-0000"}]},
        {"entities": [{"type": "phone", "text": "010-1234-5678", "start": 5}]},
        {"entities": [{"type": "phone", "text": "010-1234-5678", "start": 5, "end": 99}]},
        {"entities": [{"type": "phone", "text": "010-1234-5678", "start": True, "end": 18}]},
        {"entities": [{"type": "phone", "text": "010-1234-5678", "start": 6, "end": 19}]},
        {"entities": [{"type": "phone", "text": "010-1234-5678", "confidence": 1.5}]},
        {"entities": [{"type": "phone", "text": "010-1234-5678", "confidence": True}]},
        ["entities"],
    ],
)
async def test_extract_by_model_retries_then_refuses_invalid_answers(bad: Any) -> None:
    good = {"entities": [{"type": "phone", "text": "010-1234-5678"}]}
    retried = scripted(bad, good)
    async with running(retried.provider) as ctx:
        found = await extract(ctx, TEXT, TYPES, model=retried.provider, attempts=2)
    assert [entity.text for entity in found.entities] == ["010-1234-5678"]
    assert retried.calls == 2

    exhausted = scripted(bad)
    async with running(exhausted.provider) as ctx:
        with pytest.raises((ExtractionInvalid, ModelResponseInvalid)):
            await extract(ctx, TEXT, TYPES, model=exhausted.provider, attempts=2)
    assert exhausted.calls == 2


@pytest.mark.parametrize(
    ("types", "options", "message"),
    [
        ((), {"patterns": {}}, "types: must not be empty"),
        ((EntityType("a"), EntityType("A")), {"patterns": {}}, "names must be unique"),
        (TYPES, {"patterns": {"address": ["x"]}}, "name a type that is not a candidate"),
        (
            TYPES,
            {"patterns": {"phone": ["("]}},
            "patterns.phone: rule 1 is not a valid regular expression",
        ),
        (TYPES, {"patterns": {}, "prompt": "p"}, "prompt: is only used with a model"),
        (TYPES, {}, r"give patterns \(on the types or as patterns=\), a model, or both"),
        (TYPES, {"patterns": {}, "attempts": 0}, "attempts: must be at least 1"),
    ],
)
async def test_extract_refuses_inconsistent_arguments(
    types: tuple[EntityType, ...], options: dict[str, Any], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await extract(ctx, TEXT, types, **options)


async def test_extract_refuses_text_that_is_not_a_bounded_string() -> None:
    async with running() as ctx:
        with pytest.raises(
            ValueError,
            match=f"^blocks/extract/block.py: text: must not exceed {MAX_TEXT_CHARS} characters$",
        ):
            await extract(ctx, "x" * (MAX_TEXT_CHARS + 1), TYPES, patterns=PATTERNS)
        with pytest.raises(ValueError, match="^blocks/extract/block.py: text: must be a string$"):
            await extract(ctx, b"x", TYPES, patterns=PATTERNS)  # type: ignore[arg-type]


async def test_extract_with_an_unregistered_model_is_denied() -> None:
    model = scripted({"entities": []})
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await extract(ctx, TEXT, TYPES, model=model.provider)
    assert model.calls == 0


def released(*entities: dict[str, Any], text: Any = TEXT) -> dict[str, Any]:
    return {"text": text, "entities": list(entities)}


@pytest.mark.parametrize(
    "subject",
    [
        released(),
        released({"text": "kim@example.com", "start": 27, "end": 42}),
        released({"text": "010-9999-0000"}),
        released({"text": "kim@example.com", "start": None, "end": None}),
    ],
)
async def test_span_in_source_verifier_passes_spans_from_the_source(subject: Any) -> None:
    assert (await verified(SpanInSourceVerifier("blocks.span"), subject)).verdict is Verdict.PASS


@pytest.mark.parametrize(
    ("subject", "code"),
    [
        (released({"text": "kim@example.com", "start": 26, "end": 41}), "span_not_in_source"),
        (released({"text": "lee@example.com"}), "span_not_in_source"),
        (released({"text": "kim@example.com", "start": 42, "end": 27}), "span_not_in_source"),
        (released({"text": "kim@example.com", "start": -15, "end": 0}), "span_not_in_source"),
        (released({"text": "kim", "start": 27}), "entities_missing"),
        (released({"text": "kim", "start": "27", "end": "30"}), "entities_missing"),
        (released({"text": "kim", "start": True, "end": 30}), "entities_missing"),
        (released({"text": 1}), "entities_missing"),
        (released({"text": ""}), "entities_missing"),
        (released({"text": "", "start": 0, "end": 0}), "entities_missing"),
        (released("kim"), "entities_missing"),  # type: ignore[arg-type]
        (released(text=None), "entities_missing"),
        ({"text": TEXT, "entities": "kim"}, "entities_missing"),
        ({"text": TEXT}, "entities_missing"),
    ],
)
async def test_span_in_source_verifier_fails_spans_outside_the_source(
    subject: Any, code: str
) -> None:
    result = await verified(SpanInSourceVerifier("blocks.span"), subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == (code,)


async def test_span_in_source_verifier_reads_configured_fields() -> None:
    verifier = SpanInSourceVerifier(
        "blocks.span", field="result.found", source_field="input.body", verifier_id="spans"
    )
    subject = {
        "input": {"body": "abc"},
        "result": {"found": [{"text": "bc", "start": 1, "end": 3}]},
    }
    assert (await verified(verifier, subject)).verdict is Verdict.PASS
    assert verifier.verifier_id == "spans"


async def test_patterns_declared_on_the_types_need_no_separate_mapping() -> None:
    order = EntityType("order", "order number", patterns=(r"A-\d+",))
    async with running() as ctx:
        found = await extract(ctx, "A-12 and A-345", [order])
    assert [entity.text for entity in found.of("order")] == ["A-12", "A-345"]
    assert {entity.found_by for entity in found.entities} == {"patterns"}


async def test_patterns_on_the_types_and_the_mapping_are_both_used() -> None:
    order = EntityType("order", patterns=[r"A-\d+"])
    async with running() as ctx:
        found = await extract(ctx, "A-12 B-7", [order], patterns={"order": [r"B-\d+"]})
    assert [entity.text for entity in found.of("order")] == ["A-12", "B-7"]


def test_an_entity_type_refuses_one_string_as_its_patterns() -> None:
    with pytest.raises(ValueError, match="patterns: must be a sequence of strings, not one string"):
        EntityType("order", patterns=r"A-\d+")


PAGES = [{"id": "page-1", "text": "Total: 1,200 KRW"}, {"id": "page-2", "text": "Due 2026-12-01"}]


@pytest.mark.parametrize(
    ("entities", "evidence", "verdict", "found"),
    [
        (
            [
                {"text": "1,200", "start": 7, "end": 12, "evidence_id": "page-1"},
                {"text": "2026-12-01", "start": 4, "end": 14, "evidence_id": "page-2"},
            ],
            [PAGES],
            Verdict.PASS,
            (),
        ),
        (
            [{"text": "1,200", "start": 7, "end": 12, "evidence_id": "page-2"}],
            [PAGES],
            Verdict.FAIL,
            ("span_not_in_source",),
        ),
        (
            [{"text": "1,200", "start": 7, "end": 12, "evidence_id": "page-9"}],
            [PAGES],
            Verdict.FAIL,
            ("span_not_in_source",),
        ),
        (
            [{"text": "", "start": 7, "end": 7, "evidence_id": "page-1"}],
            [PAGES],
            Verdict.FAIL,
            ("entities_missing",),
        ),
        (
            [{"text": "1,200", "start": 7, "end": 12}],
            [PAGES],
            Verdict.FAIL,
            ("span_not_in_source",),
        ),
        (
            [{"text": "1,200", "start": 7, "end": 12}],
            [[{"id": "None", "text": "Total: 1,200 KRW"}]],
            Verdict.FAIL,
            ("span_not_in_source",),
        ),
        ([{"text": "1,200", "evidence_id": "page-1"}], [PAGES], Verdict.PASS, ()),
        ([{"text": "1,200", "evidence_id": "page-1"}], [], Verdict.UNKNOWN, ("evidence_missing",)),
        (
            [{"text": "1,200", "evidence_id": "page-1"}],
            [PAGES, [{"id": "page-1", "text": "other"}]],
            Verdict.UNKNOWN,
            ("evidence_conflict",),
        ),
    ],
)
async def test_span_in_source_reads_the_sources_from_evidence_when_told_to(
    entities: list[dict[str, Any]], evidence: list[Any], verdict: Verdict, found: tuple[str, ...]
) -> None:
    checker = SpanInSourceVerifier("spans", source_field=None)
    result = await verified(checker, {"entities": entities}, evidence)
    assert result.verdict is verdict
    assert codes(result) == found


async def test_extract_by_model_refuses_to_guess_which_occurrence_an_unpositioned_mention_is() -> (
    None
):
    text = "서울에서 서울까지"
    unpositioned = {"entities": [{"type": "city", "text": "서울"}]}
    guessing = scripted(
        unpositioned, {"entities": [{"type": "city", "text": "서울", "start": 5, "end": 7}]}
    )
    async with running(guessing.provider) as ctx:
        found = await extract(ctx, text, (EntityType("city"),), model=guessing.provider, attempts=2)
    assert [(entity.start, entity.end) for entity in found.entities] == [(5, 7)]
    assert guessing.calls == 2
    refused = scripted(unpositioned)
    async with running(refused.provider) as ctx:
        with pytest.raises(ExtractionInvalid, match="occurs 2 times"):
            await extract(ctx, text, (EntityType("city"),), model=refused.provider)
