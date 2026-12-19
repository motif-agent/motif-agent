from datetime import date
from typing import Any

import pytest

from block_fakes import running, scripted
from tystio.agent.blocks.answer import answer
from tystio.agent.blocks.batch import classify
from tystio.agent.blocks.chunk import chunk
from tystio.agent.blocks.chunk.service import MAX_CHUNKS, MAX_DOCUMENT_CHARS
from tystio.agent.blocks.common import MAX_ITEMS, MAX_TEXT_CHARS
from tystio.agent.blocks.date import resolve
from tystio.agent.blocks.entity import link
from tystio.agent.blocks.generate import generate
from tystio.agent.blocks.repository.master import MasterProvider
from tystio.agent.blocks.repository.search import Document, SearchProvider
from tystio.agent.blocks.retrieve import retrieve

OVER_TEXT = "x" * (MAX_TEXT_CHARS + 1)


async def nothing(*_: Any) -> dict[str, Any]:
    return {}


MODEL = scripted({})
SOURCE = SearchProvider("search", nothing)
MASTER = MasterProvider("master", nothing)


async def test_answer_refuses_too_many_documents_and_too_much_text() -> None:
    many = [Document(f"d{index}", "x") for index in range(MAX_ITEMS + 1)]
    large = [
        Document("a", "x" * (MAX_TEXT_CHARS // 2 + 1)),
        Document("b", "x" * (MAX_TEXT_CHARS // 2)),
    ]
    async with running(MODEL.provider) as ctx:
        with pytest.raises(ValueError, match=f"documents: must not hold more than {MAX_ITEMS}"):
            await answer(ctx, "q", many, model=MODEL.provider)
        with pytest.raises(ValueError, match="documents: their texts must not exceed"):
            await answer(ctx, "q", large, model=MODEL.provider)
        with pytest.raises(ValueError, match="question: must not exceed"):
            await answer(ctx, OVER_TEXT, [], model=MODEL.provider)


async def test_batch_refuses_too_many_inputs_and_an_input_too_large() -> None:
    async with running(MODEL.provider) as ctx:
        with pytest.raises(ValueError, match=f"texts: must not hold more than {MAX_ITEMS}"):
            await classify(ctx, ["a"] * (MAX_ITEMS + 1), ["x"], model=MODEL.provider)
        with pytest.raises(ValueError, match="texts: an input's JSON form must not exceed"):
            await classify(ctx, [{"text": OVER_TEXT}], ["x"], model=MODEL.provider)


async def test_generate_refuses_a_prompt_or_input_too_large() -> None:
    async with running(MODEL.provider) as ctx:
        with pytest.raises(ValueError, match="prompt: must not exceed"):
            await generate(ctx, OVER_TEXT, "in", model=MODEL.provider)
        with pytest.raises(ValueError, match="input: its JSON form must not exceed"):
            await generate(ctx, "p", {"text": OVER_TEXT}, model=MODEL.provider)
        with pytest.raises(ValueError, match="maximum_length: must not exceed"):
            await generate(ctx, "p", "in", model=MODEL.provider, maximum_length=MAX_TEXT_CHARS + 1)


async def test_date_entity_and_retrieve_refuse_text_too_large() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="expression: must not exceed"):
            await resolve(ctx, OVER_TEXT, today=date(2026, 1, 1))
        with pytest.raises(ValueError, match="mention: must not exceed"):
            await link(ctx, OVER_TEXT, "drug", master=MASTER)
        with pytest.raises(ValueError, match="query: must not exceed"):
            await retrieve(ctx, OVER_TEXT, source=SOURCE)
        with pytest.raises(ValueError, match=f"limit: must not exceed {MAX_ITEMS}"):
            await retrieve(ctx, "q", source=SOURCE, limit=MAX_ITEMS + 1)


async def test_chunk_refuses_a_document_too_large_or_too_many_chunks() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="document: must not exceed"):
            await chunk(ctx, "x" * (MAX_DOCUMENT_CHARS + 1), document_id="d")
        with pytest.raises(ValueError, match=f"more than {MAX_CHUNKS} chunks"):
            await chunk(ctx, "ab " * (MAX_CHUNKS + 1), size=2, overlap=0, document_id="d")
