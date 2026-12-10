from collections.abc import Mapping
from typing import Any

from motif.agent.ext.integrations.providers.contract import (
    Completion,
    ModelRefused,
    ModelRequestLike,
    checked_options,
    positive_timeout,
    reply_object,
    schema_instruction,
    texts_of,
    user_content,
    with_usage,
)
from motif.agent.sdk.errors import install_hint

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


def openai_client(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> AsyncOpenAI:
    timeout = positive_timeout(MODULE, timeout_seconds)
    return AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=timeout)


def openai_completion(
    client: AsyncOpenAI, model: str, *, options: Mapping[str, Any] | None = None
) -> Completion:
    chosen = checked_options(MODULE, options, CHAT_RESERVED_OPTIONS, PLAIN_COMPLETION_OPTIONS)

    async def complete(request: ModelRequestLike) -> dict[str, Any]:
        messages: list[ChatCompletionMessageParam] = []
        schema = getattr(request, "response_schema", None)
        instruction = schema_instruction(request.instruction, schema)
        if instruction:
            messages.append({"role": "system", "content": instruction})
        messages.append({"role": "user", "content": user_content(request)})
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
        reply = reply_object(message.content or "")
        if response.usage is None:
            return reply
        return with_usage(reply, response.usage.prompt_tokens, response.usage.completion_tokens)

    return complete


def openai_embedding(
    client: AsyncOpenAI, model: str, *, options: Mapping[str, Any] | None = None
) -> Completion:
    chosen = checked_options(MODULE, options, EMBEDDING_RESERVED_OPTIONS, PLAIN_EMBEDDING_OPTIONS)

    async def embed(request: ModelRequestLike) -> dict[str, Any]:
        texts = texts_of(MODULE, request)
        response = await client.embeddings.create(model=model, input=texts, **chosen)
        ordered = sorted(response.data, key=lambda item: item.index)
        vectors: dict[str, Any] = {"vectors": [list(item.embedding) for item in ordered]}
        usage: Usage | None = response.usage
        if usage is None:
            return vectors
        return with_usage(vectors, usage.prompt_tokens, 0)

    return embed


__all__ = ["ModelRefused", "openai_client", "openai_completion", "openai_embedding"]
