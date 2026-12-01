from types import SimpleNamespace
from typing import Any

import pytest

from motif.agent.ext.integrations.providers.openai import ModelRefused, openai_completion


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
