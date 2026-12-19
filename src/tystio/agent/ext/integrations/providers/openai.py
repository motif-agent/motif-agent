import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

from tystio.agent.kernel.digest import json_object_in
from tystio.agent.sdk.errors import install_hint

MODULE = "ext/integrations/providers/openai.py"

try:
    from openai import AsyncOpenAI
    from openai.types.chat import ChatCompletionMessageParam
    from openai.types.create_embedding_response import Usage
except ImportError as error:
    raise ImportError(
        f"{MODULE}: openai: package is not installed; {install_hint('openai')}"
    ) from error

CHAT_RESERVED_OPTIONS = frozenset({"model", "messages"})
PLAIN_COMPLETION_OPTIONS = frozenset(
    {
        "frequency_penalty",
        "logit_bias",
        "max_completion_tokens",
        "max_tokens",
        "presence_penalty",
        "reasoning_effort",
        "response_format",
        "seed",
        "stop",
        "temperature",
        "top_p",
        "verbosity",
    }
)
PLAIN_EMBEDDING_OPTIONS = frozenset(
    {
        "dimensions",
    }
)
EMBEDDING_RESERVED_OPTIONS = frozenset({"model", "input"})

DEFAULT_TIMEOUT_SECONDS = 60.0


class ModelRequestLike(Protocol):
    @property
    def instruction(self) -> str: ...

    @property
    def input(self) -> Any: ...

    @property
    def parameters(self) -> Mapping[str, Any]: ...


Completion = Callable[[ModelRequestLike], Awaitable[dict[str, Any]]]


class ModelRefused(Exception): ...


def _checked_options(
    options: Mapping[str, Any] | None, reserved: frozenset[str], plain: frozenset[str]
) -> dict[str, Any]:
    chosen = dict(options or {})
    collisions = sorted(reserved & set(chosen))
    if collisions:
        raise TypeError(f"{MODULE}: options: reserved keys {collisions}")
    beyond = sorted(set(chosen) - plain)
    if beyond:
        raise TypeError(
            f"{MODULE}: options: {beyond} are not settings of a plain model call; "
            "a provider sends one request and returns one reply"
        )
    return chosen


def _schema_instruction(instruction: str, schema: Mapping[str, Any] | None) -> str:
    if schema is None:
        return instruction
    rendered = json.dumps(dict(schema), ensure_ascii=False, sort_keys=True)
    rule = (
        f"Reply with one JSON object and nothing else. It must match this JSON Schema: {rendered}"
    )
    return f"{instruction}\n\n{rule}" if instruction else rule


def _with_usage(reply: dict[str, Any], input_tokens: int, output_tokens: int) -> dict[str, Any]:
    return {**reply, "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens}}


def openai_client(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> AsyncOpenAI:
    if timeout_seconds <= 0:
        raise ValueError(f"{MODULE}: timeout_seconds: must be positive")
    return AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=timeout_seconds)


def openai_completion(
    client: AsyncOpenAI, model: str, *, options: Mapping[str, Any] | None = None
) -> Completion:
    chosen = _checked_options(options, CHAT_RESERVED_OPTIONS, PLAIN_COMPLETION_OPTIONS)

    async def complete(request: ModelRequestLike) -> dict[str, Any]:
        messages: list[ChatCompletionMessageParam] = []
        schema = getattr(request, "response_schema", None)
        instruction = _schema_instruction(request.instruction, schema)
        if instruction:
            messages.append({"role": "system", "content": instruction})
        body = {"input": request.input, "parameters": dict(request.parameters)}
        content = json.dumps(body, ensure_ascii=False, sort_keys=True)
        messages.append({"role": "user", "content": content})
        options = dict(chosen)
        if schema is not None and "response_format" not in options:
            options["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": dict(schema), "strict": False},
            }
        response = await client.chat.completions.create(model=model, messages=messages, **options)
        if not response.choices:
            raise ValueError(f"{MODULE}: reply: the response has no choices")
        message = response.choices[0].message
        if getattr(message, "refusal", None):
            raise ModelRefused(f"{MODULE}: reply: the model refused the request")
        text = message.content or ""
        found = json_object_in(text)
        reply = {"text": text} if found is None else found
        if response.usage is None:
            return reply
        return _with_usage(reply, response.usage.prompt_tokens, response.usage.completion_tokens)

    return complete


def openai_embedding(
    client: AsyncOpenAI, model: str, *, options: Mapping[str, Any] | None = None
) -> Completion:
    chosen = _checked_options(options, EMBEDDING_RESERVED_OPTIONS, PLAIN_EMBEDDING_OPTIONS)

    async def embed(request: ModelRequestLike) -> dict[str, Any]:
        texts = request.input
        if not isinstance(texts, list) or not all(isinstance(text, str) for text in texts):
            raise ValueError(f"{MODULE}: embedding: input must be a list of strings")
        response = await client.embeddings.create(model=model, input=texts, **chosen)
        ordered = sorted(response.data, key=lambda item: item.index)
        vectors: dict[str, Any] = {"vectors": [list(item.embedding) for item in ordered]}
        usage: Usage | None = response.usage
        if usage is None:
            return vectors
        return _with_usage(vectors, usage.prompt_tokens, 0)

    return embed


__all__ = ["ModelRefused", "openai_client", "openai_completion", "openai_embedding"]
