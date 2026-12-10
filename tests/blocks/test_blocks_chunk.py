import random

import pytest

from block_fakes import running
from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.chunk.service import chunks_of
from motif.agent.blocks.document import ParsedDocument, ParsedPage
from motif.agent.blocks.repository.search import Document
from scaling import LINEAR_LIMIT, text_growth

ARTICLE = (
    "환불 규정\n\n"
    "결제 후 7일 이내에는 전액 환불됩니다. 7일이 지나면 수수료 10%를 뺍니다.\n\n"
    "교환 규정\n\n"
    "교환은 고객센터로 문의하세요. 배송비는 고객이 부담합니다."
)
ALPHABET = "가나다라 abc .!?\n\t。"


def covered(text: str, pieces: tuple[Document, ...]) -> set[int]:
    return {
        index
        for piece in pieces
        for index in range(int(piece.metadata["start"]), int(piece.metadata["end"]))
    }


async def test_chunk_splits_at_paragraphs_and_keeps_offsets_into_the_source() -> None:
    async with running() as ctx:
        pieces = await chunk(ctx, ARTICLE, size=50, overlap=0, document_id="policy")
    assert [piece.id for piece in pieces] == [f"policy#{n}" for n in range(1, len(pieces) + 1)]
    for piece in pieces:
        start, end = piece.metadata["start"], piece.metadata["end"]
        assert ARTICLE[start:end] == piece.text
        assert piece.metadata["parent_id"] == "policy"
        assert len(piece.text) <= 50
    assert pieces[0].text == "환불 규정\n\n결제 후 7일 이내에는 전액 환불됩니다."
    assert pieces[1].text == "7일이 지나면 수수료 10%를 뺍니다.\n\n교환 규정\n\n"
    assert pieces[2].text == "교환은 고객센터로 문의하세요. 배송비는 고객이 부담합니다."


async def test_chunk_overlaps_neighbours_without_splitting_words() -> None:
    text = " ".join(f"word{n}" for n in range(200))
    async with running() as ctx:
        pieces = await chunk(ctx, text, size=60, overlap=20, document_id="d")
    for before, after in zip(pieces, pieces[1:], strict=False):
        shared = before.metadata["end"] - after.metadata["start"]
        assert 0 < shared <= 20
        assert after.text.startswith("word")
        assert before.text.rstrip().split(" ")[-1].startswith("word")


async def test_chunk_keeps_pages_apart_and_carries_document_metadata() -> None:
    parsed = ParsedDocument(
        "abc123", (ParsedPage(1, "첫 쪽 내용"), ParsedPage(2, "  "), ParsedPage(3, "셋째 쪽"))
    )
    source = Document("faq", "환불은 7일 이내", 0.7, {"lang": "ko", "parent_id": "spoofed"})
    async with running() as ctx:
        pages = await chunk(ctx, parsed)
        from_document = await chunk(ctx, source, size=5, overlap=0)
    assert [(piece.id, piece.metadata["page"]) for piece in pages] == [
        ("abc123#1", 1),
        ("abc123#2", 3),
    ]
    assert pages[1].metadata["source_digest"] == "abc123"
    assert pages[1].metadata["start"] == 0
    assert from_document[0].metadata["lang"] == "ko"
    assert {piece.metadata["parent_id"] for piece in from_document} == {"faq"}
    assert all(piece.score is None for piece in from_document)
    assert "".join(piece.text for piece in from_document).replace(" ", "") == "환불은7일이내"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"document": "text"}, "plain text needs a document_id"),
        ({"document": "text", "document_id": ""}, "document_id: must be a non-empty string"),
        ({"document": 3, "document_id": None}, "must be text, a Document or a ParsedDocument"),
        ({"document": "t", "document_id": "d", "size": 0}, "size: must be a positive integer"),
        ({"document": "t", "document_id": "d", "size": 10, "overlap": 6}, "overlap: must be from"),
        ({"document": "t", "document_id": "d", "overlap": -1}, "overlap: must be from"),
    ],
)
async def test_chunk_refuses_inconsistent_arguments(
    arguments: dict[str, object], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await chunk(ctx, **arguments)  # type: ignore[arg-type]


async def test_chunk_of_empty_or_blank_text_is_empty() -> None:
    async with running() as ctx:
        assert await chunk(ctx, "", document_id="d") == ()
        assert await chunk(ctx, " \n\t ", document_id="d") == ()


@pytest.mark.parametrize("seed", range(40))
def test_chunk_invariants_hold_on_random_text(seed: int) -> None:
    generator = random.Random(seed)
    text = "".join(generator.choice(ALPHABET) for _ in range(generator.randrange(0, 600)))
    size = generator.randrange(1, 80)
    overlap = generator.randrange(0, size // 2 + 1)
    pieces = chunks_of(text, "d", size, overlap)
    assert pieces == chunks_of(text, "d", size, overlap)
    for piece in pieces:
        start, end = piece.metadata["start"], piece.metadata["end"]
        assert text[start:end] == piece.text and 0 < len(piece.text) <= size
        assert piece.text.strip()
    for before, after in zip(pieces, pieces[1:], strict=False):
        assert before.metadata["start"] < after.metadata["start"]
        assert before.metadata["end"] - after.metadata["start"] <= overlap
    visible = {index for index, character in enumerate(text) if not character.isspace()}
    assert visible <= covered(text, pieces)


def chunked(text: str) -> tuple[Document, ...]:
    pieces = chunks_of(text, "d", 1000, 200)
    assert pieces and all(len(piece.text) <= 1000 for piece in pieces)
    return pieces


@pytest.mark.parametrize("piece", ["가", "a ", "문장입니다. ", "x" * 900 + "\n\n"])
def test_chunk_runs_in_linear_time_on_a_large_document(piece: str) -> None:
    assert text_growth(chunked, piece, small=100_000) < LINEAR_LIMIT
