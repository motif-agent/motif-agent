import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.common import float_of, object_response
from motif.agent.blocks.repository.provider import JsonProvider, ResponseInvalid
from motif.agent.sdk import MODEL_ACTION, Context, OperationKind

EMBED_TASK = "embed"


class ModelResponseInvalid(ResponseInvalid): ...


@dataclass(frozen=True)
class ModelRequest:
    instruction: str
    input: Any
    parameters: Mapping[str, Any] = field(default_factory=dict)


Completion = Callable[[ModelRequest], Awaitable[Mapping[str, Any]]]
Embed = Callable[[tuple[str, ...]], Awaitable[Sequence[Sequence[float]]]]


@dataclass(frozen=True)
class ModelProvider(JsonProvider):
    name: str
    complete: Completion
    module: ClassVar[str] = "blocks/repository/model.py"
    kind: ClassVar[OperationKind] = OperationKind.MODEL_CALL
    action: ClassVar[str] = MODEL_ACTION

    async def respond(self, payload: Any) -> Any:
        return await self.complete(
            ModelRequest(payload["instruction"], payload["input"], payload["parameters"])
        )

    async def probe(self, request: ModelRequest) -> Mapping[str, Any]:
        return model_response(await self.answer_as_runtime(request_payload(request)))


def request_payload(request: ModelRequest) -> dict[str, Any]:
    return {
        "instruction": request.instruction,
        "input": request.input,
        "parameters": dict(request.parameters),
    }


def model_response(response: Any) -> Mapping[str, Any]:
    return object_response(response, ModelResponseInvalid, "blocks/repository/model.py")


def require_attempts(attempts: int, module: str) -> None:
    if attempts < 1:
        raise ValueError(f"{module}: attempts: must be at least 1")


def unit_confidence(value: Any, rejection: type[Exception], module: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise rejection(f"{module}: confidence: must be a number from 0 to 1")
    return float(value)


async def call_model(
    ctx: Context, provider: ModelProvider, request: ModelRequest
) -> Mapping[str, Any]:
    payload = request_payload(request)
    return model_response(
        await ctx.invoke(OperationKind.MODEL_CALL, provider.name, MODEL_ACTION, payload)
    )


async def read_within_attempts[Answer](
    ctx: Context,
    model: ModelProvider,
    request: ModelRequest,
    read: Callable[[Mapping[str, Any]], Answer],
    rejections: tuple[type[Exception], ...],
    attempts: int,
) -> Answer:
    retried: tuple[type[Exception], ...] = (*rejections, ModelResponseInvalid)
    for _ in range(attempts - 1):
        try:
            return read(await call_model(ctx, model, request))
        except retried:
            continue
    return read(await call_model(ctx, model, request))


def embedding_request(texts: Sequence[str]) -> ModelRequest:
    return ModelRequest("", list(texts), {"task": EMBED_TASK})


def embedding_model(name: str, embed: Embed) -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        if request.parameters.get("task") != EMBED_TASK or not isinstance(request.input, list):
            raise ValueError(
                "blocks/repository/model.py: embedding_model: answers only embedding requests; "
                "pass it as an embedder, not as a model"
            )
        vectors = await embed(tuple(str(text) for text in request.input))
        return {"vectors": [list(vector) for vector in vectors]}

    return ModelProvider(name, complete)


def embedded_vector(value: Any) -> tuple[float, ...]:
    if not isinstance(value, list) or not value:
        raise ModelResponseInvalid(
            "blocks/repository/model.py: vectors: each vector must be a non-empty list"
        )
    for element in value:
        number = float_of(element)
        if number is None or not math.isfinite(number):
            raise ModelResponseInvalid(
                "blocks/repository/model.py: vectors: elements must be finite numbers"
            )
    return tuple(float(element) for element in value)


async def embed_texts(
    ctx: Context, embedder: ModelProvider, texts: Sequence[str]
) -> tuple[tuple[float, ...], ...]:
    response = await call_model(ctx, embedder, embedding_request(texts))
    vectors = response.get("vectors")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ModelResponseInvalid(
            "blocks/repository/model.py: vectors: must be a list with one vector per text"
        )
    embedded = tuple(embedded_vector(vector) for vector in vectors)
    if len({len(vector) for vector in embedded}) > 1:
        raise ModelResponseInvalid(
            "blocks/repository/model.py: vectors: must all have the same length"
        )
    return embedded
