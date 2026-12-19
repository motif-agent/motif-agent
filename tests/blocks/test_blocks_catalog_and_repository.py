import importlib
from dataclasses import dataclass
from typing import Any, ClassVar

import pytest

from block_fakes import running, scripted
from tystio.agent.blocks import catalog
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    call_model,
    embed_texts,
    read_within_attempts,
    require_attempts,
    unit_confidence,
)
from tystio.agent.blocks.repository.provider import JsonProvider
from tystio.agent.sdk import MODEL_ACTION, NodeKind, OperationKind, node_spec_of

ROLES = {
    "answer",
    "calculate",
    "chunk",
    "clarify",
    "classify",
    "batch.classify",
    "tool.dispatch",
    "extract",
    "generate",
    "guardrail",
    "entity.link",
    "pii.mask",
    "ranking.merge",
    "document.parse",
    "normalize",
    "context.pack",
    "reconcile",
    "template.render",
    "date.resolve",
    "retrieve",
    "rerank",
    "route",
    "output.generate",
    "state.track",
    "sql.generate",
    "sql.query",
}


def test_standard_blocks_are_blocks_with_their_role_and_description() -> None:
    blocks = catalog.standard_blocks()
    specs = [node_spec_of(block) for block in blocks]
    assert all(spec is not None and spec.kind is NodeKind.BLOCK for spec in specs)
    assert {spec.role for spec in specs if spec is not None} == ROLES
    assert all(spec is not None and spec.description for spec in specs)
    assert len(blocks) == len(ROLES)
    assert blocks[: len(catalog.CORE_BLOCKS)] == catalog.CORE_BLOCKS


def test_sql_blocks_are_left_out_without_sqlglot(monkeypatch: pytest.MonkeyPatch) -> None:
    real = importlib.import_module

    def without_sqlglot(name: str, package: str | None = None) -> Any:
        if name == catalog.SQL_PACKAGE:
            raise ModuleNotFoundError("No module named 'sqlglot'", name="sqlglot")
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", without_sqlglot)
    assert catalog.sql_blocks() == ()
    assert catalog.standard_blocks() == catalog.CORE_BLOCKS


def test_sql_blocks_do_not_hide_other_import_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(name: str, package: str | None = None) -> Any:
        raise ModuleNotFoundError("No module named 'other'", name="other")

    monkeypatch.setattr(importlib, "import_module", broken)
    with pytest.raises(ModuleNotFoundError, match="other"):
        catalog.sql_blocks()


@dataclass(frozen=True)
class Bare(JsonProvider):
    name: str
    module: ClassVar[str] = "tests/bare.py"
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = "bare"


async def test_json_provider_routes_and_requires_a_response() -> None:
    bare = Bare("bare-provider")
    assert bare.route == (OperationKind.INVOKE, "bare-provider", "bare")
    with pytest.raises(
        NotImplementedError, match="tests/bare.py: respond: subclass must implement"
    ):
        await bare.respond({})
    with pytest.raises(ValueError, match="tests/bare.py: name: must be a non-empty string"):
        Bare("")


async def test_model_provider_adapter_decodes_the_request() -> None:
    model = scripted({"text": "ok"})
    provider = model.provider
    assert provider.route == (OperationKind.MODEL_CALL, "model", MODEL_ACTION)
    async with running(provider) as ctx:
        assert await call_model(ctx, provider, ModelRequest("i", [1], {"p": 2})) == {"text": "ok"}
    assert model.requests == [ModelRequest("i", [1], {"p": 2})]
    with pytest.raises(
        ValueError, match="blocks/repository/model.py: name: must be a non-empty string"
    ):
        ModelProvider("", model.complete)


async def test_read_within_attempts_retries_only_listed_rejections() -> None:
    class Rejected(Exception): ...

    def read(response: Any) -> str:
        if response.get("ok") is not True:
            raise Rejected
        return "done"

    model = scripted({"ok": False}, ["not", "an", "object"], {"ok": True})
    async with running(model.provider) as ctx:
        answer = await read_within_attempts(
            ctx, model.provider, ModelRequest("", None), read, rejections=(Rejected,), attempts=3
        )
        assert answer == "done"
        assert model.calls == 3
        other = scripted({"ok": False})
    async with running(other.provider) as ctx:
        with pytest.raises(Rejected):
            await read_within_attempts(
                ctx, other.provider, ModelRequest("", None), read, rejections=(), attempts=3
            )
    assert other.calls == 1


async def test_embed_texts_returns_one_vector_per_text() -> None:
    embedder = scripted({"vectors": [[1, 0], [0.5, 0.5]]}, name="embedder")
    async with running(embedder.provider) as ctx:
        vectors = await embed_texts(ctx, embedder.provider, ["a", "b"])
    assert vectors == ((1.0, 0.0), (0.5, 0.5))
    assert embedder.requests == [ModelRequest("", ["a", "b"], {"task": "embed"})]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ({"vectors": [[1.0]]}, "one vector per text"),
        ({"vectors": [[1.0], [1.0, 2.0]]}, "must all have the same length"),
        ({"vectors": [[1.0], "x"]}, "non-empty list"),
    ],
)
async def test_embed_texts_refuses_unusable_vectors(response: Any, message: str) -> None:
    embedder = scripted(response, name="embedder")
    async with running(embedder.provider) as ctx:
        with pytest.raises(ModelResponseInvalid, match=message):
            await embed_texts(ctx, embedder.provider, ["a", "b"])


def test_require_attempts_and_unit_confidence() -> None:
    require_attempts(1, "m")
    with pytest.raises(ValueError, match="m: attempts: must be at least 1"):
        require_attempts(0, "m")
    assert unit_confidence(None, ValueError, "m") is None
    assert unit_confidence(1, ValueError, "m") == 1.0
    assert unit_confidence(0, ValueError, "m") == 0.0
    for bad in (-0.01, 1.01, True, "0.5", [0.5]):
        with pytest.raises(KeyError, match="m: confidence: must be a number from 0 to 1"):
            unit_confidence(bad, KeyError, "m")
