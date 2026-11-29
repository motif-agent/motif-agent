from typing import Any

import pytest

from block_fakes import EventLog, running, scripted
from motif.agent.blocks.classify import Choice, Classification
from motif.agent.blocks.repository.model import ModelRequest
from motif.agent.blocks.route import RouteRule, RoutingInvalid, RoutingResult, route

ROUTES = {"refund": "refund_agent", "delivery": "delivery_agent"}


def by_model(label: str | None, confidence: float | None = None) -> Classification:
    return Classification(() if label is None else (Choice(label, confidence),), "model")


def urgent(classification: Classification) -> bool:
    return "urgent" in classification.labels


async def test_route_follows_the_label() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        routed = await route(ctx, by_model("refund", 0.9), ROUTES, fallback="human")
    assert routed == RoutingResult("refund_agent", "label")
    assert not routed.fell_back
    assert log.block_annotations()[-1] == {
        "role": "route",
        "destination": "refund_agent",
        "route_reason": "label",
    }


async def test_route_rules_come_first_and_are_recorded() -> None:
    rules = [RouteRule("urgent", "escalation", urgent)]
    log = EventLog()
    classification = Classification((Choice("urgent"), Choice("refund")), "rules")
    async with running(log=log) as ctx:
        routed = await route(ctx, classification, ROUTES, fallback="human", rules=rules)
        unmatched = await route(ctx, by_model("delivery"), {}, fallback="human", rules=rules)
    assert routed == RoutingResult("escalation", "rule", "urgent")
    assert log.block_annotations()[0]["matched_rule"] == "urgent"
    assert unmatched == RoutingResult("human", "unrouted_label")


@pytest.mark.parametrize(
    ("classification", "minimum", "expected"),
    [
        (by_model(None), None, RoutingResult("human", "no_label")),
        (by_model("refund", 0.4), 0.5, RoutingResult("human", "low_confidence")),
        (by_model("refund"), 0.5, RoutingResult("human", "low_confidence")),
        (by_model("refund", 0.5), 0.5, RoutingResult("refund_agent", "label")),
        (
            Classification((Choice("refund"),), "rules"),
            0.99,
            RoutingResult("refund_agent", "label"),
        ),
        (by_model("other", 1.0), None, RoutingResult("human", "unrouted_label")),
    ],
)
async def test_route_falls_back_for_missing_weak_or_unrouted_labels(
    classification: Classification, minimum: float | None, expected: RoutingResult
) -> None:
    async with running() as ctx:
        routed = await route(
            ctx, classification, ROUTES, fallback="human", minimum_confidence=minimum
        )
    assert routed == expected
    assert routed.fell_back is (expected.reason != "label")


async def test_route_asks_the_model_only_when_it_falls_back() -> None:
    model = scripted({"destination": "delivery_agent"})
    async with running(model.provider) as ctx:
        decided = await route(
            ctx,
            by_model("refund", 0.9),
            ROUTES,
            fallback="human",
            model=model.provider,
            prompt="where?",
            text="parcel",
        )
        assert model.calls == 0
        asked = await route(
            ctx,
            by_model(None),
            ROUTES,
            fallback="human",
            model=model.provider,
            prompt="where?",
            text={"message": "parcel"},
        )
    assert decided == RoutingResult("refund_agent", "label")
    assert asked == RoutingResult("delivery_agent", "model")
    assert model.requests == [
        ModelRequest(
            "where?",
            {"message": "parcel"},
            {"destinations": ["delivery_agent", "human", "refund_agent"]},
        )
    ]


@pytest.mark.parametrize("bad", [{"destination": "escalation"}, {}, {"destination": 1}, ["x"]])
async def test_route_by_model_retries_then_refuses_other_destinations(bad: Any) -> None:
    rules = [RouteRule("never", "escalation", lambda classification: False)]
    retried = scripted(bad, {"destination": "human"})
    async with running(retried.provider) as ctx:
        routed = await route(
            ctx,
            by_model(None),
            ROUTES,
            fallback="human",
            rules=rules,
            model=retried.provider,
            prompt="p",
            text="t",
            attempts=2,
        )
    assert routed == RoutingResult("human", "model")
    assert retried.calls == 2

    exhausted = scripted({"destination": "escalation"})
    async with running(exhausted.provider) as ctx:
        with pytest.raises(RoutingInvalid, match="outside the candidate destinations"):
            await route(
                ctx,
                by_model(None),
                ROUTES,
                fallback="human",
                model=exhausted.provider,
                prompt="p",
                text="t",
            )


async def test_route_refuses_a_rule_that_does_not_answer_a_bool() -> None:
    rules = [RouteRule("sloppy", "escalation", lambda classification: 1)]  # type: ignore[arg-type,return-value]
    async with running() as ctx:
        with pytest.raises(ValueError, match="rule 'sloppy' must answer True or False"):
            await route(ctx, by_model("refund"), ROUTES, fallback="human", rules=rules)


def always(classification: Classification) -> bool:
    return True


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"classification": "refund"}, "classification: must be a Classification"),
        ({"routes": {}}, "routes or rules must be given"),
        ({"routes": {"": "x"}}, "labels must be non-empty strings"),
        ({"routes": {"refund": ""}}, "destinations must be non-empty strings"),
        ({"fallback": ""}, "fallback: must be a non-empty string"),
        ({"rules": [RouteRule("", "x", always)]}, "names and destinations must be non-empty"),
        ({"rules": [RouteRule("a", "x", always)] * 2}, "names must be unique"),
        ({"minimum_confidence": 1.5}, "minimum_confidence: must be from 0 to 1"),
        ({"prompt": "p"}, "prompt: is only used with a model"),
        ({"text": "t"}, "text: is only used with a model"),
        ({"model": True, "text": "t"}, "prompt: a model needs a prompt"),
        ({"model": True, "prompt": "p"}, "text: a model needs the text to route"),
        ({"attempts": 0}, "attempts: must be at least 1"),
        ({"destinations": {"refund_agent", "human"}}, "leads outside the allowed destinations"),
    ],
)
async def test_route_refuses_inconsistent_arguments(
    arguments: dict[str, Any], message: str
) -> None:
    model = scripted({"destination": "human"})
    options: dict[str, Any] = {
        "classification": by_model("refund"),
        "routes": ROUTES,
        "fallback": "human",
        **arguments,
    }
    if options.get("model") is True:
        options["model"] = model.provider
    classification, routes = options.pop("classification"), options.pop("routes")
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await route(ctx, classification, routes, **options)
    assert model.calls == 0


async def test_route_accepts_destinations_that_cover_every_route() -> None:
    allowed = {"refund_agent", "delivery_agent", "human", "spare"}
    async with running() as ctx:
        routed = await route(
            ctx, by_model("delivery"), ROUTES, fallback="human", destinations=allowed
        )
    assert routed.destination == "delivery_agent"
