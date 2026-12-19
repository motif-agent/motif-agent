import codecs
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from types import TracebackType
from typing import Protocol, assert_never

from tystio.agent.kernel.checks import require_count
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.release import ReleaseDecision, ReleaseResult
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.execution.context import Context

MODULE = "sdk/release/streaming.py"

DEFAULT_CHUNK_SIZE = 4096
DEFAULT_MAX_BUFFER_BYTES = 1_048_576


UTF8_CONTINUATION_MASK = 0xC0
UTF8_CONTINUATION = 0x80


def _utf8_chunks(content: bytes, chunk_size: int) -> Iterator[bytes]:
    start = 0
    while start < len(content):
        end = min(start + chunk_size, len(content))
        while end > start and end < len(content) and _continues(content[end]):
            end -= 1
        if end == start:
            end = start + 1
            while end < len(content) and _continues(content[end]):
                end += 1
        yield content[start:end]
        start = end


def _continues(byte: int) -> bool:
    return byte & UTF8_CONTINUATION_MASK == UTF8_CONTINUATION


class StreamError(SdkError): ...


class StreamClosed(StreamError): ...


class StreamAborted(StreamError): ...


class StreamSink(Protocol):
    async def write(self, chunk: bytes) -> None: ...

    async def close(self) -> None: ...

    async def abort(self, reason: str) -> None: ...


class ListSink:
    def __init__(self) -> None:
        self.chunks: list[bytes] = []
        self.closed = False
        self.abort_reasons: list[str] = []

    async def write(self, chunk: bytes) -> None:
        self.chunks.append(chunk)

    async def close(self) -> None:
        self.closed = True

    async def abort(self, reason: str) -> None:
        self.abort_reasons.append(reason)

    @property
    def content(self) -> bytes:
        return b"".join(self.chunks)


class StreamState(StrEnum):
    OPEN = "open"
    FINISHED = "finished"
    ABORTED = "aborted"


@dataclass(frozen=True)
class StreamOutcome:
    released: bool
    reason: str


class VerifiedStream:
    def __init__(
        self,
        sink: StreamSink,
        release_fn: Callable[[str], Awaitable[ReleaseResult]],
        *,
        requires_assurance: bool = True,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        max_buffer_bytes: int = DEFAULT_MAX_BUFFER_BYTES,
    ) -> None:
        require_count(MODULE, "chunk_size", chunk_size, at_least=1)
        require_count(MODULE, "max_buffer_bytes", max_buffer_bytes, at_least=1)
        self._sink = sink
        self._release_fn = release_fn
        self._requires_assurance = requires_assurance
        self._chunk_size = chunk_size
        self._max_buffer_bytes = max_buffer_bytes
        self._decoder = codecs.getincrementaldecoder("utf-8")("strict")
        self._text_parts: list[str] = []
        self._buffered_bytes = 0
        self._state = StreamState.OPEN
        self._abort_reason = ""
        self._finishing = False

    @classmethod
    def for_context(
        cls,
        sink: StreamSink,
        context: Context,
        *,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        max_buffer_bytes: int = DEFAULT_MAX_BUFFER_BYTES,
    ) -> "VerifiedStream":
        return cls(
            sink,
            context.release,
            chunk_size=chunk_size,
            max_buffer_bytes=max_buffer_bytes,
        )

    @property
    def state(self) -> StreamState:
        return self._state

    async def feed(self, chunk: bytes) -> None:
        self._require_open()
        if not self._requires_assurance:
            await self._sink.write(chunk)
            return
        self._buffered_bytes += len(chunk)
        if self._buffered_bytes > self._max_buffer_bytes:
            await self._fail("buffer_limit_exceeded")
        try:
            self._text_parts.append(self._decoder.decode(chunk, final=False))
        except UnicodeDecodeError:
            await self._fail("invalid_utf8")

    async def finish(self) -> StreamOutcome:
        self._require_open()
        self._finishing = True
        if not self._requires_assurance:
            self._state = StreamState.FINISHED
            await self._sink.close()
            return StreamOutcome(True, "passthrough")
        try:
            self._text_parts.append(self._decoder.decode(b"", final=True))
        except UnicodeDecodeError:
            await self._fail("invalid_utf8")
        text = "".join(self._text_parts)
        self._discard_buffer()
        try:
            result = await self._release_fn(text)
        except BaseException:
            if self._state is StreamState.OPEN:
                await self._abort("release_error")
            raise
        if self._state is StreamState.ABORTED:
            return StreamOutcome(False, self._abort_reason)
        verified = self._verified_content(result, text)
        if isinstance(verified, str):
            await self._abort(verified)
            return StreamOutcome(False, verified)
        if not await self._emit(verified):
            return StreamOutcome(False, self._abort_reason)
        return StreamOutcome(True, result.reason)

    async def cancel(self, reason: str = "cancelled") -> None:
        if self._state is StreamState.OPEN:
            await self._abort(reason)

    async def __aenter__(self) -> "VerifiedStream":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._state is StreamState.OPEN:
            await self._abort("cancelled" if exc_type is None else "exception")

    def _verified_content(self, result: ReleaseResult, text: str) -> bytes | str:
        if result.decision is not ReleaseDecision.RELEASE:
            return f"{result.decision}:{result.reason}"
        if result.content is None:
            return "release_without_content"
        if result.content != snapshot_of(text).content:
            return "released_content_mismatch"
        return text.encode("utf-8")

    async def _emit(self, content: bytes) -> bool:
        try:
            for chunk in _utf8_chunks(content, self._chunk_size):
                if self._state is StreamState.ABORTED:
                    return False
                await self._sink.write(chunk)
            if self._state is StreamState.ABORTED:
                return False
            self._state = StreamState.FINISHED
            await self._sink.close()
        except BaseException:
            if self._state is not StreamState.ABORTED:
                self._state = StreamState.ABORTED
                self._abort_reason = "sink_error"
                await self._sink.abort("sink_error")
            raise
        return True

    def _require_open(self) -> None:
        state = self._state
        if state is StreamState.ABORTED:
            raise StreamAborted(f"{MODULE}: stream: aborted: {self._abort_reason}")
        if state is StreamState.FINISHED:
            raise StreamClosed(f"{MODULE}: stream: already finished")
        if state is StreamState.OPEN:
            if self._finishing:
                raise StreamClosed(f"{MODULE}: stream: already finishing")
            return
        assert_never(state)

    def _discard_buffer(self) -> None:
        self._text_parts = []
        self._buffered_bytes = 0

    async def _abort(self, reason: str) -> None:
        self._state = StreamState.ABORTED
        self._abort_reason = reason
        self._discard_buffer()
        await self._sink.abort(reason)

    async def _fail(self, reason: str) -> None:
        await self._abort(reason)
        raise StreamAborted(f"{MODULE}: stream: aborted: {reason}")


__all__ = [
    "ListSink",
    "StreamAborted",
    "StreamClosed",
    "StreamError",
    "StreamOutcome",
    "StreamSink",
    "StreamState",
    "VerifiedStream",
]
