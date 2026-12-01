import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol


class ModelRequestLike(Protocol):
    @property
    def instruction(self) -> str: ...

    @property
    def input(self) -> Any: ...

    @property
    def parameters(self) -> Mapping[str, Any]: ...


Completion = Callable[[ModelRequestLike], Awaitable[dict[str, Any]]]


class ModelRefused(Exception): ...


def install_hint(extra: str) -> str:
    return f"install the optional dependency with: pip install 'motif-agent[{extra}]'"


def positive_timeout(module: str, seconds: float) -> float:
    if seconds <= 0:
        raise ValueError(f"{module}: timeout_seconds: must be positive")
    return seconds


def checked_options(
    module: str,
    options: Mapping[str, Any] | None,
    reserved: frozenset[str],
    plain: frozenset[str],
) -> dict[str, Any]:
    chosen = dict(options or {})
    collisions = sorted(reserved & set(chosen))
    if collisions:
        raise TypeError(f"{module}: options: reserved keys {collisions}")
    beyond = sorted(set(chosen) - plain)
    if beyond:
        raise TypeError(
            f"{module}: options: {beyond} are not settings of a plain model call; "
            "a provider sends one request and returns one reply"
        )
    return chosen


def user_content(request: ModelRequestLike) -> str:
    body = {"input": request.input, "parameters": dict(request.parameters)}
    return json.dumps(body, ensure_ascii=False, sort_keys=True)


def schema_instruction(instruction: str, schema: Mapping[str, Any] | None) -> str:
    """The system instruction, plus the JSON Schema the reply must match when one is given.

    Blocks such as ``extract``, ``classify`` and ``text_to_sql`` read named fields from the
    reply; without the schema a real model cannot know which fields to return.
    """
    if schema is None:
        return instruction
    rendered = json.dumps(dict(schema), ensure_ascii=False, sort_keys=True)
    rule = (
        f"Reply with one JSON object and nothing else. It must match this JSON Schema: {rendered}"
    )
    return f"{instruction}\n\n{rule}" if instruction else rule


def reply_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        stripped = stripped.removeprefix("```json").removeprefix("```").removesuffix("```")
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return {"text": text}
    return parsed if isinstance(parsed, dict) else {"text": text}


def with_usage(reply: dict[str, Any], input_tokens: int, output_tokens: int) -> dict[str, Any]:
    return {**reply, "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens}}


def texts_of(module: str, request: ModelRequestLike) -> list[str]:
    texts = request.input
    if not isinstance(texts, list) or not all(isinstance(text, str) for text in texts):
        raise ValueError(f"{module}: embedding: input must be a list of strings")
    return texts
