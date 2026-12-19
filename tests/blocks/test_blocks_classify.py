from typing import Any

import pytest

from block_fakes import EventLog, codes, plain, running, scripted, verified
from tystio.agent.blocks import batch
from tystio.agent.blocks.classify import (
    AllowedLabelVerifier,
    Choice,
    Classification,
    ClassificationInvalid,
    Label,
    classify,
)
from tystio.agent.blocks.common import MAX_TEXT_CHARS
from tystio.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.sdk import Verdict

LABELS = (Label("refund", "money back"), Label("delivery"), Label("other"))
RULES = {"refund": [r"환불", r"refund"], "delivery": [r"배송", r"deliver"]}
VECTORS = {"refund": [[1.0, 0.0], [0.8, 0.6]], "delivery": [[0.0, 1.0]]}


def decided(log: EventLog) -> list[str | None]:
    return [attributes.get("decided_by") for attributes in log.block_annotations()]


async def test_classify_by_rules_picks_the_first_matching_label() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        single = await classify(ctx, "환불 and 배송 please", LABELS, rules=RULES)
        multiple = await classify(ctx, "환불 and 배송 please", LABELS, rules=RULES, multiple=True)
        nothing = await classify(ctx, "hello", LABELS, rules=RULES)
    assert single == Classification((Choice("refund"),), "rules")
    assert (single.label, single.confidence, single.labels) == ("refund", None, ("refund",))
    assert multiple.labels == ("refund", "delivery")
    assert nothing == Classification((), "rules")
    assert (nothing.label, nothing.confidence, nothing.labels) == (None, None, ())
    assert decided(log) == ["rules", "rules", "rules"]


async def test_classify_falls_back_from_rules_to_the_model() -> None:
    model = scripted({"label": "OTHER", "confidence": 0.7})
    log = EventLog()
    async with running(model.provider, log=log) as ctx:
        by_rules = await classify(ctx, "refund now", LABELS, rules=RULES, model=model.provider)
        by_model = await classify(
            ctx, "hello", LABELS, rules=RULES, model=model.provider, prompt="intent?"
        )
    assert by_rules.decided_by == "rules"
    assert by_model == Classification((Choice("other", 0.7),), "model")
    assert plain(model.requests) == [
        ModelRequest(
            "intent?",
            "hello",
            {
                "labels": [
                    {"name": "refund", "description": "money back"},
                    {"name": "delivery", "description": ""},
                    {"name": "other", "description": ""},
                ],
                "multiple": False,
            },
        )
    ]
    assert decided(log) == ["rules", "model"]


async def test_classify_by_model_accepts_structured_input_and_no_label() -> None:
    model = scripted({"label": None})
    async with running(model.provider) as ctx:
        answered = await classify(ctx, {"subject": "hi", "body": "?"}, LABELS, model=model.provider)
    assert answered == Classification((), "model")
    assert model.requests[0].input == {"subject": "hi", "body": "?"}


async def test_classify_by_model_reads_several_labels() -> None:
    model = scripted(
        {"labels": ["Refund", {"name": "delivery", "confidence": 0.4}, {"name": "refund"}]}
    )
    async with running(model.provider) as ctx:
        answered = await classify(ctx, "x", LABELS, model=model.provider, multiple=True)
    assert answered.choices == (Choice("refund"), Choice("delivery", 0.4))
    assert model.requests[0].parameters["multiple"] is True


@pytest.mark.parametrize(
    ("multiple", "bad"),
    [
        (False, {}),
        (False, {"label": "billing"}),
        (False, {"label": 3}),
        (False, {"label": "refund", "confidence": 2}),
        (False, {"label": "refund", "confidence": "high"}),
        (False, ["refund"]),
        (True, {"label": "refund"}),
        (True, {"labels": "refund"}),
        (True, {"labels": ["billing"]}),
        (True, {"labels": [{"name": "refund", "confidence": -0.1}]}),
    ],
)
async def test_classify_by_model_retries_then_refuses_invalid_answers(
    multiple: bool, bad: Any
) -> None:
    good = {"labels": ["refund"]} if multiple else {"label": "refund"}
    retried = scripted(bad, good)
    async with running(retried.provider) as ctx:
        answered = await classify(
            ctx, "x", LABELS, model=retried.provider, multiple=multiple, attempts=2
        )
    assert answered.label == "refund"
    assert retried.calls == 2

    exhausted = scripted(bad)
    async with running(exhausted.provider) as ctx:
        with pytest.raises((ClassificationInvalid, ModelResponseInvalid)):
            await classify(ctx, "x", LABELS, model=exhausted.provider, multiple=multiple)
    assert exhausted.calls == 1


async def test_classify_by_embedding_picks_the_most_similar_label() -> None:
    embedder = scripted({"vectors": [[0.6, 0.8]]}, name="embedder")
    log = EventLog()
    async with running(embedder.provider, log=log) as ctx:
        nearest = await classify(
            ctx, "where is my parcel", LABELS, embedder=embedder.provider, label_vectors=VECTORS
        )
        several = await classify(
            ctx,
            "where is my parcel",
            LABELS,
            embedder=embedder.provider,
            label_vectors=VECTORS,
            minimum_similarity=0.5,
            multiple=True,
        )
    assert nearest.decided_by == "embedding"
    assert nearest.label == "refund"
    assert nearest.confidence == pytest.approx(0.96)
    assert [(choice.name, round(choice.confidence or 0, 2)) for choice in several.choices] == [
        ("refund", 0.96),
        ("delivery", 0.8),
    ]
    assert embedder.requests[0] == ModelRequest("", ["where is my parcel"], {"task": "embed"})
    assert decided(log) == ["embedding", "embedding"]


async def test_classify_by_embedding_clamps_negative_similarity_and_applies_the_threshold() -> None:
    embedder = scripted({"vectors": [[-1.0, 0.0]]}, name="embedder")
    model = scripted({"label": "other"})
    async with running(embedder.provider, model.provider) as ctx:
        opposite = await classify(
            ctx, "x", LABELS, embedder=embedder.provider, label_vectors={"refund": [[1.0, 0.0]]}
        )
        unmatched = await classify(
            ctx,
            "x",
            LABELS,
            embedder=embedder.provider,
            label_vectors=VECTORS,
            minimum_similarity=0.9,
        )
        handed_on = await classify(
            ctx,
            "x",
            LABELS,
            rules=RULES,
            embedder=embedder.provider,
            label_vectors=VECTORS,
            minimum_similarity=0.9,
            model=model.provider,
        )
    assert opposite.choices == (Choice("refund", 0.0),)
    assert unmatched == Classification((), "embedding")
    assert handed_on == Classification((Choice("other"),), "model")
    assert embedder.calls == 3
    assert model.calls == 1


@pytest.mark.parametrize(
    ("response", "error", "message"),
    [
        ({"vectors": [[1.0, 0.0, 0.0]]}, ClassificationInvalid, "differs in dimension"),
        ({"vectors": [[0.0, 0.0]]}, ClassificationInvalid, "must not be a zero vector"),
        ({"vectors": []}, ModelResponseInvalid, "one vector per text"),
        ({"embedding": [1.0, 0.0]}, ModelResponseInvalid, "one vector per text"),
        ({"vectors": [[]]}, ModelResponseInvalid, "non-empty list"),
        ({"vectors": [[1.0, "x"]]}, ModelResponseInvalid, "finite numbers"),
        ({"vectors": [[1.0, True]]}, ModelResponseInvalid, "finite numbers"),
    ],
)
async def test_classify_by_embedding_refuses_unusable_vectors(
    response: Any, error: type[Exception], message: str
) -> None:
    embedder = scripted(response, name="embedder")
    async with running(embedder.provider) as ctx:
        with pytest.raises(error, match=message):
            await classify(ctx, "x", LABELS, embedder=embedder.provider, label_vectors=VECTORS)


@pytest.mark.parametrize(
    ("text", "options", "message"),
    [
        ("x", {}, "method: give rules, an embedder, or a model"),
        ("x", {"labels": ()}, "labels: must not be empty"),
        ("x", {"labels": (Label("a"), Label(" A "))}, "names must be unique"),
        ("x", {"rules": {"billing": ["x"]}}, "name a label that is not a candidate"),
        (
            "x",
            {"rules": {"refund": ["[a"]}},
            "rules.refund: rule 1 is not a valid regular expression",
        ),
        ({"t": "x"}, {"rules": RULES}, "rules need a string input"),
        ("x", {"rules": RULES, "prompt": "p"}, "prompt: is only used with a model"),
        ("x", {"rules": RULES, "attempts": 0}, "attempts: must be at least 1"),
        ("x", {"rules": RULES, "label_vectors": VECTORS}, "only used with an embedder"),
        ("x", {"rules": RULES, "minimum_similarity": 0.5}, "only used with an embedder"),
        ("x", {"embedder": True}, "embedder: needs label_vectors"),
        ("x", {"embedder": True, "label_vectors": {}}, "label_vectors: must not be empty"),
        ("x", {"embedder": True, "label_vectors": {"z": [[1.0]]}}, "not a candidate"),
        ("x", {"embedder": True, "label_vectors": {"refund": []}}, "at least one vector"),
        (
            "x",
            {"embedder": True, "label_vectors": {"refund": [[1.0], [1.0, 2.0]]}},
            "share one non-zero dimension",
        ),
        ("x", {"embedder": True, "label_vectors": {"refund": [[]]}}, "share one non-zero"),
        ("x", {"embedder": True, "label_vectors": {"refund": [[0.0, 0.0]]}}, "zero vector"),
        ({"t": "x"}, {"embedder": True, "label_vectors": VECTORS}, "embedding needs a string"),
        (
            "x",
            {"embedder": True, "label_vectors": VECTORS, "minimum_similarity": 1.5},
            "must be from -1 to 1",
        ),
        ("x", {"embedder": True, "label_vectors": VECTORS, "multiple": True}, "minimum_similarity"),
    ],
)
async def test_classify_refuses_inconsistent_arguments(
    text: Any, options: dict[str, Any], message: str
) -> None:
    embedder = scripted({"vectors": [[1.0, 0.0]]}, name="embedder")
    labels = options.pop("labels", LABELS)
    if options.get("embedder") is True:
        options["embedder"] = embedder.provider
    async with running(embedder.provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await classify(ctx, text, labels, **options)
    assert embedder.calls == 0


async def test_classify_with_an_unregistered_model_is_denied() -> None:
    model = scripted({"label": "refund"})
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await classify(ctx, "x", LABELS, model=model.provider)
    assert model.calls == 0


async def test_batch_classify_uses_rules_first_and_one_model_call_for_the_rest() -> None:
    model = scripted(
        {"results": [{"label": "other", "confidence": 0.3}, {"label": None}]},
        {"results": [{"label": "Refund"}]},
    )
    texts = ["환불해 주세요", "hello", "배송 언제", "?"]
    async with running(model.provider) as ctx:
        results = await batch.classify(ctx, texts, LABELS, rules=RULES, model=model.provider)
        structured = await batch.classify(ctx, [{"subject": "money"}], LABELS, model=model.provider)
    assert results == (
        Classification((Choice("refund"),), "rules"),
        Classification((Choice("other", 0.3),), "model"),
        Classification((Choice("delivery"),), "rules"),
        Classification((), "model"),
    )
    assert model.requests[0].input == ["hello", "?"]
    assert model.requests[0].parameters == {
        "labels": [
            {"name": "refund", "description": "money back"},
            {"name": "delivery", "description": ""},
            {"name": "other", "description": ""},
        ],
        "multiple": False,
        "batch": True,
    }
    assert model.requests[1].input == [{"subject": "money"}]
    assert structured == (Classification((Choice("refund"),), "model"),)


async def test_batch_classify_asks_once_per_distinct_input_and_splits_large_batches() -> None:
    model = scripted(
        {"results": [{"label": "other"}, {"label": "delivery"}]},
        {"results": [{"label": "refund"}]},
    )
    texts = ["hi", "where?", "hi", "환불", "where?", "money?"]
    structured = scripted({"results": [{"label": "other"}]}, name="structured")
    async with running(model.provider, structured.provider) as ctx:
        results = await batch.classify(
            ctx, texts, LABELS, rules=RULES, model=model.provider, batch_size=2
        )
        same = await batch.classify(
            ctx, [{"q": 1, "r": 2}, {"r": 2, "q": 1}], LABELS, model=structured.provider
        )
    assert [request.input for request in model.requests] == [["hi", "where?"], ["money?"]]
    assert [(result.label, result.decided_by) for result in results] == [
        ("other", "model"),
        ("delivery", "model"),
        ("other", "model"),
        ("refund", "rules"),
        ("delivery", "model"),
        ("refund", "model"),
    ]
    assert structured.requests[0].input == [{"q": 1, "r": 2}]
    assert [result.label for result in same] == ["other", "other"]


@pytest.mark.parametrize("batch_size", [0, -1, True])
async def test_batch_classify_refuses_a_batch_size_below_one(batch_size: int) -> None:
    model = scripted({"results": []})
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match="batch_size: must be at least 1"):
            await batch.classify(ctx, ["x"], LABELS, model=model.provider, batch_size=batch_size)
        with pytest.raises(ValueError, match="every input must be a JSON value"):
            await batch.classify(ctx, [{"x": {1, 2}}], LABELS, model=model.provider)
    assert model.calls == 0


async def test_batch_classify_skips_the_model_when_rules_decide_everything() -> None:
    model = scripted({"results": []})
    async with running(model.provider) as ctx:
        decided_by_rules = await batch.classify(
            ctx, ["refund", "deliver"], LABELS, rules=RULES, model=model.provider
        )
        rules_only = await batch.classify(ctx, ["refund", "hi"], LABELS, rules=RULES)
        empty = await batch.classify(ctx, [], LABELS, model=model.provider)
    assert [result.label for result in decided_by_rules] == ["refund", "delivery"]
    assert rules_only == (
        Classification((Choice("refund"),), "rules"),
        Classification((), "rules"),
    )
    assert empty == ()
    assert model.calls == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"results": [{"label": "other"}]},
        {"results": "other"},
        {"results": ["other", "other"]},
        {"results": [{"label": "billing"}, {"label": "other"}]},
        {"results": [{}, {"label": "other"}]},
    ],
)
async def test_batch_classify_retries_then_refuses_invalid_answers(bad: Any) -> None:
    good = {"results": [{"label": "other"}, {"label": "other"}]}
    retried = scripted(bad, good)
    async with running(retried.provider) as ctx:
        results = await batch.classify(ctx, ["a", "b"], LABELS, model=retried.provider, attempts=2)
    assert [result.label for result in results] == ["other", "other"]
    assert retried.calls == 2

    exhausted = scripted(bad)
    async with running(exhausted.provider) as ctx:
        with pytest.raises(ClassificationInvalid):
            await batch.classify(ctx, ["a", "b"], LABELS, model=exhausted.provider, attempts=2)
    assert exhausted.calls == 2


async def test_batch_classify_refuses_inconsistent_arguments() -> None:
    model = scripted({"results": []})
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match="give rules, an embedder, or a model"):
            await batch.classify(ctx, ["a"], LABELS)
        with pytest.raises(ValueError, match="rules need a string input"):
            await batch.classify(ctx, ["a", {"t": "b"}], LABELS, rules=RULES)
        with pytest.raises(ValueError, match="prompt: is only used with a model"):
            await batch.classify(ctx, ["a"], LABELS, rules=RULES, prompt="p")


async def test_classify_refuses_text_over_the_character_limit() -> None:
    long = "x" * (MAX_TEXT_CHARS + 1)
    limit = f": text: must not exceed {MAX_TEXT_CHARS} characters$"
    model = scripted({"results": []})
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match=f"^blocks/classify/block.py{limit}"):
            await classify(ctx, long, LABELS, rules=RULES)
        with pytest.raises(ValueError, match=f"^blocks/batch/block.py{limit}"):
            await batch.classify(ctx, ["a", long], LABELS, model=model.provider)
    assert model.calls == 0


@pytest.mark.parametrize(
    "subject",
    [{"label": "refund"}, {"label": ["refund", "delivery"]}],
)
async def test_allowed_label_verifier_passes_known_labels(subject: Any) -> None:
    verifier = AllowedLabelVerifier("blocks.label", ["refund", "delivery"])
    assert (await verified(verifier, subject)).verdict is Verdict.PASS


@pytest.mark.parametrize(
    ("subject", "code"),
    [
        ({"label": "billing"}, "label_not_allowed"),
        ({"label": ["refund", "billing"]}, "label_not_allowed"),
        ({"label": "Refund"}, "label_not_allowed"),
        ({"label": None}, "label_missing"),
        ({"label": []}, "label_missing"),
        ({"label": ["refund", 1]}, "label_missing"),
        ({"other": "refund"}, "label_missing"),
        ("refund", "label_missing"),
    ],
)
async def test_allowed_label_verifier_fails_other_labels(subject: Any, code: str) -> None:
    result = await verified(AllowedLabelVerifier("blocks.label", ["refund", "delivery"]), subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == (code,)


async def test_allowed_label_verifier_reads_a_nested_field() -> None:
    verifier = AllowedLabelVerifier("blocks.label", {"a"}, field="intent.name", verifier_id="v")
    assert (await verified(verifier, {"intent": {"name": "a"}})).verdict is Verdict.PASS
    failed = await verified(verifier, {"intent": {"name": "b"}})
    assert failed.diagnostics[0].target == "intent.name"
