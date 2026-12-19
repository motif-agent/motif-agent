from types import SimpleNamespace
from typing import Any

import pytest

from tystio.agent.ext.integrations.providers.openai import (
    ModelRefused,
    openai_completion,
    openai_embedding,
)


class Request:
    instruction = ""
    input: Any = "hello"
    parameters: dict[str, Any] = {}


def client_replying(response: Any) -> Any:
    async def create(**kwargs: Any) -> Any:
        return response

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


async def test_a_response_without_choices_is_an_invalid_reply() -> None:
    complete = openai_completion(client_replying(SimpleNamespace(choices=[], usage=None)), "m")
    with pytest.raises(ValueError, match="no choices"):
        await complete(Request())


async def test_a_message_without_a_refusal_field_is_read() -> None:
    message = SimpleNamespace(content='{"answer": 1}')
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)
    reply = await openai_completion(client_replying(response), "m")(Request())
    assert reply == {"answer": 1}


async def test_a_refusal_is_still_raised() -> None:
    message = SimpleNamespace(content=None, refusal="no")
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)
    with pytest.raises(ModelRefused):
        await openai_completion(client_replying(response), "m")(Request())


class SchemaRequest:
    instruction = "Extract the fields."
    input: Any = "Policy P-1, premium 12.50"
    parameters: dict[str, Any] = {}
    response_schema: dict[str, Any] = {
        "type": "object",
        "properties": {"premium": {"type": "string"}},
        "required": ["premium"],
    }


async def test_a_response_schema_reaches_the_model_as_instruction_and_response_format() -> None:
    sent: list[dict[str, Any]] = []
    message = SimpleNamespace(content='{"premium": "12.50"}')
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

    async def create(**kwargs: Any) -> Any:
        sent.append(kwargs)
        return response

    client: Any = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    assert await openai_completion(client, "m")(SchemaRequest()) == {"premium": "12.50"}
    system = sent[0]["messages"][0]
    assert system["role"] == "system" and '"premium"' in system["content"]
    assert system["content"].startswith("Extract the fields.")
    assert sent[0]["response_format"]["json_schema"]["schema"] == SchemaRequest.response_schema


async def test_a_caller_chosen_response_format_is_kept() -> None:
    sent: list[dict[str, Any]] = []
    message = SimpleNamespace(content='{"premium": "1"}')
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

    async def create(**kwargs: Any) -> Any:
        sent.append(kwargs)
        return response

    client: Any = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    chosen = {"type": "json_object"}
    await openai_completion(client, "m", options={"response_format": chosen})(SchemaRequest())
    assert sent[0]["response_format"] == chosen


async def test_an_embedding_reply_without_usage_returns_the_vectors() -> None:
    async def create(**kwargs: Any) -> Any:
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=1, embedding=[0.5]),
                SimpleNamespace(index=0, embedding=[0.25]),
            ],
            usage=None,
        )

    class Texts(Request):
        input: Any = ["a", "b"]

    client: Any = SimpleNamespace(embeddings=SimpleNamespace(create=create))
    assert await openai_embedding(client, "m")(Texts()) == {"vectors": [[0.25], [0.5]]}
