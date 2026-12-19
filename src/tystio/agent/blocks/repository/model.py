import json
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, ClassVar

from tystio.agent.blocks.common import float_of, object_response
from tystio.agent.blocks.repository.provider import JsonProvider, ResponseInvalid, invoke_provider
from tystio.agent.kernel.checks import require_count
from tystio.agent.kernel.digest import json_object_in
from tystio.agent.sdk import MODEL_ACTION, Context, OperationKind, VerificationCalls

MODULE = "blocks/repository/model.py"

EMBED_TASK = "embed"
PARSE_TASK = "parse"


class ModelResponseInvalid(ResponseInvalid): ...


@dataclass(frozen=True)
class ModelRequest:
    instruction: str
    input: Any
    parameters: Mapping[str, Any] = field(default_factory=dict)
    response_schema: Mapping[str, Any] | None = None


Completion = Callable[[ModelRequest], Awaitable[Mapping[str, Any]]]
Embed = Callable[[tuple[str, ...]], Awaitable[Sequence[Sequence[float]]]]
Chat = Callable[[str], Awaitable[str]]
TASKS_NOT_FOR_CHAT = MappingProxyType(
    {
        EMBED_TASK: "cannot answer embedding requests; pass an embedding_model as the embedder",
        PARSE_TASK: (
            "cannot read document bytes as text; pass a ParserProvider such as "
            "ParserProvider.pymupdf() or a ModelProvider for a model that reads documents"
        ),
    }
)


@dataclass(frozen=True)
class ModelProvider(JsonProvider):
    name: str
    complete: Completion
    module: ClassVar[str] = MODULE
    kind: ClassVar[OperationKind] = OperationKind.MODEL_CALL
    action: ClassVar[str] = MODEL_ACTION

    async def respond(self, payload: Any) -> Any:
        return await self.complete(
            ModelRequest(
                payload["instruction"],
                payload["input"],
                payload["parameters"],
                payload.get("response_schema"),
            )
        )

    async def probe(self, request: ModelRequest) -> Mapping[str, Any]:
        return model_response(await self.answer_as_runtime(request_payload(request)))


def request_payload(request: ModelRequest) -> dict[str, Any]:
    payload = {
        "instruction": request.instruction,
        "input": request.input,
        "parameters": dict(request.parameters),
    }
    if request.response_schema is not None:
        payload["response_schema"] = dict(request.response_schema)
    return payload


def object_schema(properties: Mapping[str, Any], required: Sequence[str]) -> dict[str, Any]:
    return {"type": "object", "properties": dict(properties), "required": list(required)}


def chat_prompt(request: ModelRequest) -> str:
    settings = {key: value for key, value in request.parameters.items() if key != "task"}
    parts = [request.instruction.strip() or "Complete the task for the input."]
    parts.append("Input:\n" + json.dumps(request.input, ensure_ascii=False, indent=2))
    if settings:
        parts.append("Settings:\n" + json.dumps(settings, ensure_ascii=False, indent=2))
    if request.response_schema is None:
        parts.append("Reply with one JSON object and nothing else.")
    else:
        schema = json.dumps(request.response_schema, ensure_ascii=False, indent=2)
        parts.append(
            "Reply with one JSON object and nothing else. It must match this JSON Schema:\n"
            + schema
        )
    return "\n\n".join(parts)


def reply_object(reply: str) -> dict[str, Any]:
    found = json_object_in(reply)
    return {"unparsed_reply": reply} if found is None else found


def chat_model(name: str, chat: Chat) -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        refusal = TASKS_NOT_FOR_CHAT.get(str(request.parameters.get("task")))
        if refusal is not None:
            raise ValueError(f"{MODULE}: chat_model: {refusal}")
        reply = await chat(chat_prompt(request))
        if not isinstance(reply, str):
            raise ModelResponseInvalid(f"{MODULE}: chat: must return a string")
        return reply_object(reply)

    return ModelProvider(name, complete)


def model_response(response: Any) -> Mapping[str, Any]:
    return object_response(response, ModelResponseInvalid, MODULE)


def require_attempts(attempts: int, module: str) -> None:
    require_count(module, "attempts", attempts, at_least=1)


def unit_confidence(value: Any, rejection: type[Exception], module: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise rejection(f"{module}: confidence: must be a number from 0 to 1")
    return float(value)


async def call_model(
    ctx: Context, provider: ModelProvider, request: ModelRequest
) -> Mapping[str, Any]:
    return model_response(await invoke_provider(ctx, provider, request_payload(request)))


async def judgement_of(
    calls: VerificationCalls, judge: ModelProvider, request: ModelRequest
) -> Mapping[str, Any]:
    return model_response(await calls.invoke(judge.name, judge.action, request_payload(request)))


async def judged_flag(
    calls: VerificationCalls, judge: ModelProvider, request: ModelRequest, field: str
) -> bool | None:
    """The judge's boolean answer in ``field``; None when it answered anything else."""
    try:
        judgement = await judgement_of(calls, judge, request)
    except ModelResponseInvalid:
        return None
    flag = judgement.get(field)
    return flag if isinstance(flag, bool) else None


async def read_within_attempts[Answer](
    ctx: Context,
    model: ModelProvider,
    request: ModelRequest,
    read: Callable[[Mapping[str, Any]], Answer],
    *,
    rejections: tuple[type[Exception], ...],
    attempts: int,
) -> Answer:
    """Retry only rejected answers; an error from the provider call itself propagates."""
    retried: tuple[type[Exception], ...] = (*rejections, ModelResponseInvalid)
    for _ in range(attempts - 1):
        try:
            response = await call_model(ctx, model, request)
        except ModelResponseInvalid:
            continue
        try:
            return read(response)
        except retried:
            continue
    return read(await call_model(ctx, model, request))


def embedding_request(texts: Sequence[str]) -> ModelRequest:
    return ModelRequest("", list(texts), {"task": EMBED_TASK})


def embedding_model(name: str, embed: Embed) -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        if request.parameters.get("task") != EMBED_TASK or not isinstance(request.input, list):
            raise ValueError(
                f"{MODULE}: embedding_model: answers only embedding requests; "
                "pass it as an embedder, not as a model"
            )
        vectors = await embed(tuple(str(text) for text in request.input))
        return {"vectors": [list(vector) for vector in vectors]}

    return ModelProvider(name, complete)


def embedded_vector(value: Any) -> tuple[float, ...]:
    if not isinstance(value, list) or not value:
        raise ModelResponseInvalid(f"{MODULE}: vectors: each vector must be a non-empty list")
    for element in value:
        number = float_of(element)
        if number is None or not math.isfinite(number):
            raise ModelResponseInvalid(f"{MODULE}: vectors: elements must be finite numbers")
    return tuple(float(element) for element in value)


async def embed_texts(
    ctx: Context, embedder: ModelProvider, texts: Sequence[str]
) -> tuple[tuple[float, ...], ...]:
    response = await call_model(ctx, embedder, embedding_request(texts))
    vectors = response.get("vectors")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ModelResponseInvalid(f"{MODULE}: vectors: must be a list with one vector per text")
    embedded = tuple(embedded_vector(vector) for vector in vectors)
    if len({len(vector) for vector in embedded}) > 1:
        raise ModelResponseInvalid(f"{MODULE}: vectors: must all have the same length")
    return embedded
