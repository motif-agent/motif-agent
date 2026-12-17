from collections.abc import Awaitable, Callable

import pytest

from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.digest import snapshot_of
from motif.agent.sdk.release.streaming import (
    ListSink,
    StreamAborted,
    StreamClosed,
    StreamState,
    VerifiedStream,
)

Release = Callable[[str], Awaitable[ReleaseResult]]


def releasing(decision: ReleaseDecision = ReleaseDecision.RELEASE) -> Release:
    async def release(text: str) -> ReleaseResult:
        return ReleaseResult(decision, snapshot_of(text).content, "checked")

    return release


def releasing_content(content: bytes | None) -> Release:
    async def release(text: str) -> ReleaseResult:
        return ReleaseResult(ReleaseDecision.RELEASE, content, "checked")

    return release


async def test_a_verified_stream_writes_only_after_the_release() -> None:
    sink = ListSink()
    stream = VerifiedStream(sink, releasing(), chunk_size=2)
    await stream.feed("안녕".encode())
    assert sink.chunks == []
    outcome = await stream.finish()
    assert outcome.released and outcome.reason == "checked"
    assert sink.content == "안녕".encode()
    assert sink.closed
    assert stream.state is StreamState.FINISHED


async def test_a_passthrough_stream_writes_at_once_and_closes() -> None:
    sink = ListSink()
    stream = VerifiedStream(sink, releasing(), requires_assurance=False)
    await stream.feed(b"raw")
    assert sink.content == b"raw"
    outcome = await stream.finish()
    assert (outcome.released, outcome.reason, sink.closed) == (True, "passthrough", True)


async def test_a_buffer_over_its_limit_aborts_the_stream() -> None:
    sink = ListSink()
    stream = VerifiedStream(sink, releasing(), max_buffer_bytes=3)
    with pytest.raises(StreamAborted, match="buffer_limit_exceeded"):
        await stream.feed(b"four")
    assert sink.abort_reasons == ["buffer_limit_exceeded"]
    with pytest.raises(StreamAborted, match="aborted: buffer_limit_exceeded"):
        await stream.feed(b"x")


@pytest.mark.parametrize("chunks", [[b"\xff"], [b"\xe2\x82"]])
async def test_bytes_that_are_not_utf8_abort_the_stream(chunks: list[bytes]) -> None:
    sink = ListSink()
    stream = VerifiedStream(sink, releasing())
    with pytest.raises(StreamAborted, match="invalid_utf8"):
        for chunk in chunks:
            await stream.feed(chunk)
        await stream.finish()
    assert sink.abort_reasons == ["invalid_utf8"]


@pytest.mark.parametrize(
    ("release", "reason"),
    [
        (releasing(ReleaseDecision.BLOCK), "block:checked"),
        (releasing_content(None), "release_without_content"),
        (releasing_content(snapshot_of("other").content), "released_content_mismatch"),
    ],
)
async def test_a_release_that_does_not_cover_the_text_writes_nothing(
    release: Release, reason: str
) -> None:
    sink = ListSink()
    stream = VerifiedStream(sink, release)
    await stream.feed(b"text")
    outcome = await stream.finish()
    assert (outcome.released, outcome.reason) == (False, reason)
    assert sink.chunks == []
    assert sink.abort_reasons == [reason]


async def test_a_release_that_raises_aborts_and_reraises() -> None:
    async def failing(text: str) -> ReleaseResult:
        raise RuntimeError("verifier down")

    sink = ListSink()
    stream = VerifiedStream(sink, failing)
    await stream.feed(b"text")
    with pytest.raises(RuntimeError, match="verifier down"):
        await stream.finish()
    assert sink.abort_reasons == ["release_error"]
    assert stream.state is StreamState.ABORTED


async def test_a_stream_cancelled_during_its_release_reports_the_cancel() -> None:
    sink = ListSink()
    stream: VerifiedStream

    async def cancelling(text: str) -> ReleaseResult:
        await stream.cancel("client_left")
        return await releasing()(text)

    stream = VerifiedStream(sink, cancelling)
    await stream.feed(b"text")
    outcome = await stream.finish()
    assert (outcome.released, outcome.reason) == (False, "client_left")
    assert sink.chunks == []


async def test_a_sink_that_fails_while_writing_aborts_the_stream() -> None:
    class Failing(ListSink):
        async def write(self, chunk: bytes) -> None:
            raise OSError("closed by peer")

    sink = Failing()
    stream = VerifiedStream(sink, releasing())
    await stream.feed(b"text")
    with pytest.raises(OSError, match="closed by peer"):
        await stream.finish()
    assert sink.abort_reasons == ["sink_error"]
    assert stream.state is StreamState.ABORTED


async def test_a_stream_aborted_while_it_writes_stops_writing() -> None:
    class Interrupting(ListSink):
        async def write(self, chunk: bytes) -> None:
            await super().write(chunk)
            await stream.cancel("client_left")

    sink = Interrupting()
    stream = VerifiedStream(sink, releasing(), chunk_size=1)
    await stream.feed(b"abc")
    outcome = await stream.finish()
    assert (outcome.released, outcome.reason) == (False, "client_left")
    assert sink.chunks == [b"a"]


async def test_a_finished_stream_refuses_more_input() -> None:
    stream = VerifiedStream(ListSink(), releasing())
    await stream.finish()
    with pytest.raises(StreamClosed, match="already finished"):
        await stream.feed(b"late")


async def test_leaving_the_block_open_aborts_the_stream() -> None:
    sink = ListSink()
    async with VerifiedStream(sink, releasing()) as stream:
        await stream.feed(b"text")
    assert sink.abort_reasons == ["cancelled"]
    other = ListSink()
    with pytest.raises(ValueError, match="boom"):
        async with VerifiedStream(other, releasing()):
            raise ValueError("boom")
    assert other.abort_reasons == ["exception"]


async def test_cancelling_a_finished_stream_does_nothing() -> None:
    sink = ListSink()
    stream = VerifiedStream(sink, releasing())
    await stream.finish()
    await stream.cancel()
    assert sink.abort_reasons == []
