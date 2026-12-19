from collections.abc import Collection, Mapping, Sequence
from typing import Any

from tystio.agent.blocks.classify import Classification
from tystio.agent.blocks.common import string_tuple
from tystio.agent.blocks.repository.model import ModelProvider, require_attempts
from tystio.agent.blocks.route.service import RouteRule, RoutingResult, chosen_route, route_by_model
from tystio.agent.kernel.checks import is_nonempty_text
from tystio.agent.sdk import Context, block

MODULE = "blocks/route/block.py"


def require_destinations(
    routes: Mapping[str, str],
    fallback: str,
    rules: Sequence[RouteRule],
    minimum_confidence: float | None,
) -> None:
    if not routes and not rules:
        raise ValueError(f"{MODULE}: routes: routes or rules must be given")
    if not all(is_nonempty_text(label) for label in routes):
        raise ValueError(f"{MODULE}: routes: labels must be non-empty strings")
    if not all(is_nonempty_text(destination) for destination in routes.values()):
        raise ValueError(f"{MODULE}: routes: destinations must be non-empty strings")
    if not is_nonempty_text(fallback):
        raise ValueError(f"{MODULE}: fallback: must be a non-empty string")
    names = [rule.name for rule in rules]
    if not all(
        is_nonempty_text(rule.name) and is_nonempty_text(rule.destination) for rule in rules
    ):
        raise ValueError(f"{MODULE}: rules: names and destinations must be non-empty strings")
    if len(set(names)) != len(names):
        raise ValueError(f"{MODULE}: rules: names must be unique")
    if minimum_confidence is not None and not 0 <= minimum_confidence <= 1:
        raise ValueError(f"{MODULE}: minimum_confidence: must be from 0 to 1")


def require_model_arguments(
    model: ModelProvider | None, prompt: str | None, text: object, attempts: int
) -> None:
    if model is None and prompt is not None:
        raise ValueError(f"{MODULE}: prompt: is only used with a model")
    if model is None and text is not None:
        raise ValueError(f"{MODULE}: text: is only used with a model")
    if model is not None and text is None:
        raise ValueError(f"{MODULE}: text: a model needs the text to route")
    require_attempts(attempts, MODULE)


def require_consistent_arguments(
    classification: Classification,
    routes: Mapping[str, str],
    fallback: str,
    rules: Sequence[RouteRule],
    *,
    minimum_confidence: float | None,
    destinations: Collection[str] | None,
    model: ModelProvider | None,
    prompt: str | None,
    text: str | Mapping[str, Any] | None,
    attempts: int,
) -> None:
    if not isinstance(classification, Classification):
        raise ValueError(f"{MODULE}: classification: must be a Classification")
    require_destinations(routes, fallback, rules, minimum_confidence)
    require_model_arguments(model, prompt, text, attempts)
    reachable = {*routes.values(), fallback, *(rule.destination for rule in rules)}
    if destinations is not None and not reachable <= set(
        string_tuple(MODULE, "destinations", destinations)
    ):
        raise ValueError(f"{MODULE}: destinations: a route leads outside the allowed destinations")


@block(role="route", description="Choose an execution path from a classification (does not run it)")
async def route(
    ctx: Context,
    classification: Classification,
    routes: Mapping[str, str],
    *,
    fallback: str,
    rules: Sequence[RouteRule] = (),
    minimum_confidence: float | None = None,
    destinations: Collection[str] | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    text: str | Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> RoutingResult:
    require_consistent_arguments(
        classification,
        routes,
        fallback,
        rules,
        minimum_confidence=minimum_confidence,
        destinations=destinations,
        model=model,
        prompt=prompt,
        text=text,
        attempts=attempts,
    )
    routing = chosen_route(
        classification, routes, fallback, rules, minimum_confidence=minimum_confidence
    )
    if model is not None and routing.fell_back and text is not None:
        candidates = sorted({*routes.values(), fallback})
        routing = await route_by_model(
            ctx, model, text, prompt, candidates=candidates, attempts=attempts
        )
    ctx.annotate("destination", routing.destination)
    ctx.annotate("route_reason", routing.reason)
    if routing.matched_rule is not None:
        ctx.annotate("matched_rule", routing.matched_rule)
    return routing
