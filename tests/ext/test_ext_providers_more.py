from collections.abc import Mapping
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from openai import AsyncOpenAI

from tystio.agent.ext.integrations.providers.openai import (
    openai_client,
    openai_completion,
    openai_embedding,
)
from tystio.agent.sdk.errors import install_hint


@dataclass
class Request:
    instruction: str = ""
    input: Any = "hello"
    parameters: Mapping[str, Any] = field(default_factory=dict)


class FakeOpenAI:
    def __init__(self, chat_response: Any = None, embedding_response: Any = None) -> None:
        self.chat_calls: list[dict[str, Any]] = []
        self.embedding_calls: list[dict[str, Any]] = []

        async def create_chat(**kwargs: Any) -> Any:
            self.chat_calls.append(kwargs)
            return chat_response

        async def create_embedding(**kwargs: Any) -> Any:
            self.embedding_calls.append(kwargs)
            return embedding_response

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create_chat))
        self.embeddings = SimpleNamespace(create=create_embedding)


def chat(content: str | None, usage: Any = None) -> Any:
    message = SimpleNamespace(content=content, refusal=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def test_install_hint_names_the_extra() -> None:
    assert (
        install_hint("x") == "install the optional dependency with: pip install 'tystio-agent[x]'"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('  ```json\n{"a": 2}\n```  ', {"a": 2}),
        ('```\n{"a": 3}\n```', {"a": 3}),
        ('Here it is: {"a": 4} done', {"a": 4}),
        ('```JSON\n{"a": 5}\n```', {"a": 5}),
        ('[{"a": 6}]', {"a": 6}),
        ("[1, 2]", {"text": "[1, 2]"}),
        ("plain words", {"text": "plain words"}),
        ("", {"text": ""}),
    ],
)
async def test_the_reply_is_the_first_json_object_or_the_text(
    text: str, expected: dict[str, Any]
) -> None:
    reply = await openai_completion(FakeOpenAI(chat(text)), "m")(Request())  # type: ignore[arg-type]
    assert reply == expected


async def test_completion_sends_system_and_user_messages_with_options() -> None:
    usage = SimpleNamespace(prompt_tokens=11, completion_tokens=7)
    client = FakeOpenAI(chat('{"answer": 42}', usage))
    complete = openai_completion(client, "gpt-x", options={"temperature": 0, "seed": 3})  # type: ignore[arg-type]
    reply = await complete(Request("Be brief.", {"q": "ü"}, {"lang": "en"}))
    assert reply == {"answer": 42, "usage": {"input_tokens": 11, "output_tokens": 7}}
    assert client.chat_calls == [
        {
            "model": "gpt-x",
            "messages": [
                {"role": "system", "content": "Be brief."},
                {"role": "user", "content": '{"input": {"q": "ü"}, "parameters": {"lang": "en"}}'},
            ],
            "temperature": 0,
            "seed": 3,
        }
    ]
    empty = await openai_completion(FakeOpenAI(chat(None)), "m")(Request())  # type: ignore[arg-type]
    assert empty == {"text": ""}


def test_completion_and_embedding_refuse_reserved_or_unknown_options() -> None:
    client: Any = FakeOpenAI()
    assert openai_completion(client, "m", options={"seed": 1}) is not None
    with pytest.raises(TypeError, match=r"openai.py: options: reserved keys \['messages'\]"):
        openai_completion(client, "m", options={"messages": []})
    with pytest.raises(TypeError, match=r"\['stream'\] are not settings of a plain model call"):
        openai_completion(client, "m", options={"stream": True})
    with pytest.raises(TypeError, match="reserved keys"):
        openai_embedding(client, "m", options={"input": []})
    with pytest.raises(TypeError, match="not settings of a plain model call"):
        openai_embedding(client, "m", options={"encoding_format": "float"})


async def test_embedding_orders_vectors_by_index_and_reports_usage() -> None:
    response = SimpleNamespace(
        data=[
            SimpleNamespace(index=1, embedding=(0.3, 0.4)),
            SimpleNamespace(index=0, embedding=(0.1, 0.2)),
        ],
        usage=SimpleNamespace(prompt_tokens=5),
    )
    client = FakeOpenAI(embedding_response=response)
    embed = openai_embedding(client, "emb", options={"dimensions": 2})  # type: ignore[arg-type]
    result = await embed(Request(input=["first", "second"]))
    assert result == {
        "vectors": [[0.1, 0.2], [0.3, 0.4]],
        "usage": {"input_tokens": 5, "output_tokens": 0},
    }
    assert client.embedding_calls == [
        {"model": "emb", "input": ["first", "second"], "dimensions": 2}
    ]
    for bad in ("one", ["one", 1]):
        with pytest.raises(
            ValueError, match="openai.py: embedding: input must be a list of strings"
        ):
            await embed(Request(input=bad))
    assert len(client.embedding_calls) == 1


def test_openai_client_applies_base_url_key_and_timeout() -> None:
    client = openai_client(base_url="http://localhost:9/v1", api_key="test-key", timeout_seconds=3)
    assert isinstance(client, AsyncOpenAI)
    assert str(client.base_url) == "http://localhost:9/v1/"
    assert client.api_key == "test-key"
    assert client.timeout == 3
    with pytest.raises(ValueError, match="timeout_seconds: must be positive"):
        openai_client(api_key="k", timeout_seconds=0)
