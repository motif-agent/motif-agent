from collections.abc import Collection, Mapping, Sequence
from typing import Any

from motif.agent.blocks.classify import Classification
from motif.agent.blocks.common import is_name
from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.route.service import RouteRule, RoutingResult, chosen_route, route_by_model
from motif.agent.sdk import Context, block


def _require_destinations(
    routes: Mapping[str, str],
    fallback: str,
    rules: Sequence[RouteRule],
    minimum_confidence: float | None,
) -> None:
    if not routes and not rules:
        raise ValueError("blocks/route/block.py: routes: routes or rules must be given")
    if not all(isinstance(label, str) and label for label in routes):
        raise ValueError("blocks/route/block.py: routes: labels must be non-empty strings")
    if not all(is_name(destination) for destination in routes.values()):
        raise ValueError("blocks/route/block.py: routes: destinations must be non-empty strings")
    if not is_name(fallback):
        raise ValueError("blocks/route/block.py: fallback: must be a non-empty string")
    names = [rule.name for rule in rules]
    if not all(is_name(rule.name) and is_name(rule.destination) for rule in rules):
        raise ValueError(
            "blocks/route/block.py: rules: names and destinations must be non-empty strings"
        )
    if len(set(names)) != len(names):
        raise ValueError("blocks/route/block.py: rules: names must be unique")
    if minimum_confidence is not None and not 0 <= minimum_confidence <= 1:
        raise ValueError("blocks/route/block.py: minimum_confidence: must be from 0 to 1")


def _require_model_arguments(
    model: ModelProvider | None, prompt: str | None, text: object, attempts: int
) -> None:
    if model is None and prompt is not None:
        raise ValueError("blocks/route/block.py: prompt: is only used with a model")
    if model is None and text is not None:
        raise ValueError("blocks/route/block.py: text: is only used with a model")
    if model is not None and text is None:
        raise ValueError("blocks/route/block.py: text: a model needs the text to route")
    require_attempts(attempts, "blocks/route/block.py")


def require_consistent_arguments(
    classification: Classification,
    routes: Mapping[str, str],
    fallback: str,
    rules: Sequence[RouteRule],
    minimum_confidence: float | None,
    destinations: Collection[str] | None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    text: str | Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> None:
    if not isinstance(classification, Classification):
        raise ValueError("blocks/route/block.py: classification: must be a Classification")
    _require_destinations(routes, fallback, rules, minimum_confidence)
    _require_model_arguments(model, prompt, text, attempts)
    reachable = {*routes.values(), fallback, *(rule.destination for rule in rules)}
    if destinations is not None and not reachable <= set(destinations):
        raise ValueError(
            "blocks/route/block.py: destinations: a route leads outside the allowed destinations"
        )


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
        minimum_confidence,
        destinations,
        model,
        prompt,
        text,
        attempts,
    )
    routing = chosen_route(classification, routes, fallback, rules, minimum_confidence)
    if model is not None and routing.fell_back and text is not None:
        candidates = sorted({*routes.values(), fallback})
        routing = await route_by_model(ctx, model, text, prompt or "", candidates, attempts)
    ctx.annotate("destination", routing.destination)
    ctx.annotate("route_reason", routing.reason)
    if routing.matched_rule is not None:
        ctx.annotate("matched_rule", routing.matched_rule)
    return routing
