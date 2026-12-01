import pytest

from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.digest import snapshot_of
from motif.agent.sdk.release.streaming import ListSink, VerifiedStream


async def _released(text: str) -> ReleaseResult:
    return ReleaseResult(ReleaseDecision.RELEASE, snapshot_of(text).content, "ok")


async def _emitted(text: str, chunk_size: int, feed_size: int = 7) -> list[bytes]:
    sink = ListSink()
    stream = VerifiedStream(sink, _released, chunk_size=chunk_size)
    raw = text.encode("utf-8")
    for start in range(0, len(raw), feed_size):
        await stream.feed(raw[start : start + feed_size])
    outcome = await stream.finish()
    assert outcome.released
    assert sink.closed
    assert sink.content == raw
    return sink.chunks


KOREAN = "안녕하세요" * 300
EMOJI = "a😀b😀😀c" * 50
MIXED = "x" + "한😀" * 40 + "é"


@pytest.mark.parametrize("text", [KOREAN, EMOJI, MIXED], ids=["korean", "emoji", "mixed"])
@pytest.mark.parametrize("chunk_size", [1, 2, 3, 4, 5, 7, 4096])
async def test_every_emitted_chunk_is_valid_utf8_on_its_own(text: str, chunk_size: int) -> None:
    chunks = await _emitted(text, chunk_size)
    for chunk in chunks:
        assert chunk
        chunk.decode("utf-8")
    assert "".join(chunk.decode("utf-8") for chunk in chunks) == text


async def test_chunks_stay_within_the_size_unless_one_character_is_larger() -> None:
    chunks = await _emitted(EMOJI, 5)
    assert all(len(chunk) <= 5 for chunk in chunks)
    single = await _emitted("😀😀", 2)
    assert single == ["😀".encode(), "😀".encode()]


async def test_a_boundary_inside_a_korean_character_moves_back_to_the_character_start() -> None:
    # "안녕" is 6 bytes; a 4-byte chunk would end inside the second character.
    chunks = await _emitted("안녕", 4)
    assert chunks == ["안".encode(), "녕".encode()]
    ascii_chunks = await _emitted("abcdef", 4)
    assert ascii_chunks == [b"abcd", b"ef"]
