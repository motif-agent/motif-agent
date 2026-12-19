from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from tystio.agent.blocks.classify import Classification
from tystio.agent.blocks.common import BlockInvalid
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from tystio.agent.sdk import Context

MODULE = "blocks/route/service.py"

RouteReason = Literal["rule", "label", "model", "no_label", "low_confidence", "unrouted_label"]
DESTINATION_FIELD = "destination"
ROUTE_PROMPT = "Choose the one destination from the settings that should handle the input."
FALLBACK_REASONS: frozenset[RouteReason] = frozenset(
    {"no_label", "low_confidence", "unrouted_label"}
)


class RoutingInvalid(BlockInvalid): ...


@dataclass(frozen=True)
class RouteRule:
    name: str
    destination: str
    when: Callable[[Classification], bool]


@dataclass(frozen=True)
class RoutingResult:
    destination: str
    reason: RouteReason
    matched_rule: str | None = None

    @property
    def fell_back(self) -> bool:
        return self.reason in FALLBACK_REASONS


def rule_applies(rule: RouteRule, classification: Classification) -> bool:
    answer = rule.when(classification)
    if not isinstance(answer, bool):
        raise ValueError(f"{MODULE}: rules: rule '{rule.name}' must answer True or False")
    return answer


def below_minimum(classification: Classification, minimum_confidence: float | None) -> bool:
    if minimum_confidence is None or classification.decided_by == "rules":
        return False
    confidence = classification.confidence
    return confidence is None or confidence < minimum_confidence


def chosen_route(
    classification: Classification,
    routes: Mapping[str, str],
    fallback: str,
    rules: Sequence[RouteRule],
    *,
    minimum_confidence: float | None,
) -> RoutingResult:
    for rule in rules:
        if rule_applies(rule, classification):
            return RoutingResult(rule.destination, "rule", rule.name)
    label = classification.label
    if label is None:
        return RoutingResult(fallback, "no_label")
    if below_minimum(classification, minimum_confidence):
        return RoutingResult(fallback, "low_confidence")
    if label not in routes:
        return RoutingResult(fallback, "unrouted_label")
    return RoutingResult(routes[label], "label")


def destination_of(response: Mapping[str, Any], candidates: Sequence[str]) -> str:
    answer = response.get(DESTINATION_FIELD)
    if not isinstance(answer, str) or answer not in candidates:
        raise RoutingInvalid(
            f"{MODULE}: destination: model answered outside the candidate destinations"
        )
    return answer


async def route_by_model(
    ctx: Context,
    model: ModelProvider,
    text: str | Mapping[str, Any],
    prompt: str | None,
    *,
    candidates: Sequence[str],
    attempts: int,
) -> RoutingResult:
    schema = object_schema({DESTINATION_FIELD: {"enum": list(candidates)}}, [DESTINATION_FIELD])
    request = ModelRequest(prompt or ROUTE_PROMPT, text, {"destinations": list(candidates)}, schema)
    destination = await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: destination_of(response, candidates),
        rejections=(RoutingInvalid,),
        attempts=attempts,
    )
    return RoutingResult(destination, "model")
