import asyncio
import queue
import threading
import time
import weakref
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Self

from motif.agent.core import forking
from motif.agent.core.audit import AuditEvent, AuditSink, AuditUnavailable
from motif.agent.ext.audit_jsonl import JsonlAuditSink
from motif.agent.ext.audit_outbox import LocalAuditLog, OutboxAuditSink
from motif.agent.ext.audit_sqlite import IN_MEMORY_DATABASE, SqliteAuditSink

MODULE = "ext/audit_async.py"
DEFAULT_MAX_PENDING = 1024
DEFAULT_MAX_BATCH = 256
_INHERITED_STORES: list[SqliteAuditSink] = []


@dataclass(eq=False)
class _Write:
    event: AuditEvent
    loop: asyncio.AbstractEventLoop
    slots: asyncio.Semaphore
    future: "asyncio.Future[None]" = field(init=False)
    claimed: bool = False
    withdrawn: bool = False

    def __post_init__(self) -> None:
        self.future = self.loop.create_future()
        self.future.add_done_callback(_consume_outcome)


def _consume_outcome(future: "asyncio.Future[None]") -> None:
    if not future.cancelled():
        future.exception()


def _resolve(write: _Write, error: BaseException | None) -> None:
    write.slots.release()
    if write.future.done():
        return
    if error is None:
        write.future.set_result(None)
    else:
        write.future.set_exception(error)


class ThreadedAuditSink:
    def __init__(
        self,
        inner: AuditSink,
        *,
        max_pending: int = DEFAULT_MAX_PENDING,
        write_timeout: float | None = None,
        max_batch: int = DEFAULT_MAX_BATCH,
        max_delay: float = 0.0,
    ) -> None:
        if max_pending < 1:
            raise ValueError(f"{MODULE}: max_pending: must be at least 1")
        if write_timeout is not None and write_timeout <= 0:
            raise ValueError(f"{MODULE}: write_timeout: must be positive")
        if max_batch < 1:
            raise ValueError(f"{MODULE}: max_batch: must be at least 1")
        if max_delay < 0:
            raise ValueError(f"{MODULE}: max_delay: must not be negative")
        self._inner = inner
        self._max_pending = max_pending
        self._write_timeout = write_timeout
        self._max_batch = max_batch
        self._max_delay = max_delay
        self._lock = threading.Lock()
        self._queue: queue.SimpleQueue[_Write | None] = queue.SimpleQueue()
        self._pending: set[_Write] = set()
        self._slots: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
            weakref.WeakKeyDictionary()
        )
        self._thread: threading.Thread | None = None
        self._failure: BaseException | None = None
        self._closed = False
        self._quiesce = forking.Quiesce()
        forking.track(self)

    @property
    def inner(self) -> AuditSink:
        return self._inner

    @property
    def max_batch(self) -> int:
        return self._max_batch

    @property
    def max_delay(self) -> float:
        return self._max_delay

    @property
    def failed(self) -> bool:
        return self._failure is not None

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._pending)

    async def append(self, event: AuditEvent) -> None:
        self._require_usable()
        write: _Write | None = None
        try:
            async with asyncio.timeout(self._write_timeout):
                write = await self._submit(event)
                await asyncio.shield(write.future)
        except TimeoutError as error:
            self._withdraw(write)
            raise AuditUnavailable(
                f"{MODULE}: append: the write did not finish within {self._write_timeout}s"
            ) from error

    def _withdraw(self, write: _Write | None) -> None:
        if write is None:
            return
        with self._lock:
            if not write.claimed:
                write.withdrawn = True

    def _claim(self, batch: list[_Write]) -> list[_Write]:
        with self._lock:
            kept = [write for write in batch if not write.withdrawn]
            for write in kept:
                write.claimed = True
        for write in batch:
            if write.withdrawn:
                self._complete(
                    write,
                    AuditUnavailable(
                        f"{MODULE}: append: event {write.event.event_id}: withdrawn after its "
                        "write timeout and not recorded"
                    ),
                )
        return kept

    def _require_usable(self) -> None:
        with self._lock:
            self._refuse_if_unusable()

    def _refuse_if_unusable(self) -> None:
        if self._failure is not None:
            raise AuditUnavailable(
                f"{MODULE}: append: the writer thread stopped: {self._failure!r}"
            ) from self._failure
        if self._closed:
            raise AuditUnavailable(f"{MODULE}: append: sink is closed")

    def _slots_for(self, loop: asyncio.AbstractEventLoop) -> asyncio.Semaphore:
        with self._lock:
            slots = self._slots.get(loop)
            if slots is None:
                slots = asyncio.Semaphore(self._max_pending)
                self._slots[loop] = slots
            return slots

    async def _submit(self, event: AuditEvent) -> _Write:
        loop = asyncio.get_running_loop()
        slots = self._slots_for(loop)
        await slots.acquire()
        write = _Write(event, loop, slots)
        try:
            with self._lock:
                self._refuse_if_unusable()
                self._pending.add(write)
                self._queue.put(write)
                self._ensure_thread()
        except BaseException:
            slots.release()
            raise
        return write

    def _ensure_thread(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="motif-audit-writer", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while (first := self._queue.get()) is not None:
                batch, last = self._gather(first)
                with self._quiesce:
                    self._write_batch(batch)
                if last:
                    return
        except BaseException as error:
            self._die(error)

    def _gather(self, first: _Write) -> tuple[list[_Write], bool]:
        batch = [first]
        deadline = time.monotonic() + self._max_delay if self._max_delay > 0 else None
        while len(batch) < self._max_batch:
            try:
                if deadline is None:
                    write = self._queue.get_nowait()
                else:
                    write = self._queue.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                break
            if write is None:
                return batch, True
            batch.append(write)
        return batch, False

    def _batch_writer(self) -> Callable[[Sequence[AuditEvent]], None] | None:
        writer = getattr(self._inner, "append_many", None)
        return writer if callable(writer) else None

    def _write_batch(self, batch: list[_Write]) -> None:
        batch = self._claim(batch)
        writer = self._batch_writer() if len(batch) > 1 else None
        if writer is None:
            for write in batch:
                self._write(write)
            return
        try:
            writer(tuple(write.event for write in batch))
        except Exception as error:
            for write in batch:
                failure = AuditUnavailable(
                    f"{MODULE}: append: event {write.event.event_id}: a batch of {len(batch)} "
                    f"events was not recorded as a whole: {error}"
                )
                failure.__cause__ = error
                self._complete(write, failure)
        else:
            for write in batch:
                self._complete(write, None)

    def _write(self, write: _Write) -> None:
        try:
            self._inner.append(write.event)
        except Exception as error:
            self._complete(write, error)
        else:
            self._complete(write, None)

    def before_fork(self) -> None:
        self._quiesce.hold_for_fork()

    def after_fork_in_parent(self) -> None:
        self._quiesce.release_in_parent()

    def after_fork_in_child(self) -> None:
        orphaned = tuple(self._pending)
        self._quiesce.renew_in_child()
        self._lock = threading.Lock()
        self._queue = queue.SimpleQueue()
        self._pending = set()
        self._thread = None
        for write in orphaned:
            try:
                _resolve(
                    write,
                    AuditUnavailable(
                        f"{MODULE}: append: queued before a fork and not written in the "
                        "child process"
                    ),
                )
            except RuntimeError:
                continue
        self._renew_inner_in_child()

    def _renew_inner_in_child(self) -> None:
        return

    def _complete(self, write: _Write, error: BaseException | None) -> None:
        with self._lock:
            if write not in self._pending:
                return
            self._pending.discard(write)
        self._deliver(write, error)

    def _die(self, error: BaseException) -> None:
        with self._lock:
            self._failure = error
            orphaned = tuple(self._pending)
            self._pending.clear()
        for write in orphaned:
            self._deliver(
                write,
                AuditUnavailable(f"{MODULE}: append: the writer thread stopped: {error!r}"),
            )

    def _deliver(self, write: _Write, error: BaseException | None) -> None:
        try:
            write.loop.call_soon_threadsafe(_resolve, write, error)
        except RuntimeError:
            return

    def close(self, timeout: float | None = None) -> None:
        with self._lock:
            already = self._closed
            self._closed = True
            thread = self._thread
            if not already:
                self._queue.put(None)
        if thread is not None:
            thread.join(timeout)
        if already or (thread is not None and thread.is_alive()):
            return
        closer = getattr(self._inner, "close", None)
        if callable(closer):
            closer()

    async def aclose(self) -> None:
        await asyncio.to_thread(self.close)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()


class AsyncJsonlAuditSink(ThreadedAuditSink):
    def __init__(
        self,
        path: str | Path,
        *,
        durable: bool = True,
        max_pending: int = DEFAULT_MAX_PENDING,
        write_timeout: float | None = None,
        max_batch: int = DEFAULT_MAX_BATCH,
        max_delay: float = 0.0,
    ) -> None:
        self._log = JsonlAuditSink(path, durable=durable)
        super().__init__(
            self._log,
            max_pending=max_pending,
            write_timeout=write_timeout,
            max_batch=max_batch,
            max_delay=max_delay,
        )

    @property
    def path(self) -> Path:
        return self._log.path


class AsyncSqliteAuditSink(ThreadedAuditSink):
    def __init__(
        self,
        path: str | Path,
        *,
        max_pending: int = DEFAULT_MAX_PENDING,
        write_timeout: float | None = None,
        max_batch: int = DEFAULT_MAX_BATCH,
        max_delay: float = 0.0,
    ) -> None:
        self._store = SqliteAuditSink(path)
        super().__init__(
            self._store,
            max_pending=max_pending,
            write_timeout=write_timeout,
            max_batch=max_batch,
            max_delay=max_delay,
        )

    @property
    def path(self) -> Path:
        return self._store.path

    def events_for_run(self, run_id: str) -> tuple[AuditEvent, ...]:
        return self._store.events_for_run(run_id)

    def _renew_inner_in_child(self) -> None:
        inherited = self._store
        if self._closed or str(inherited.path) == IN_MEMORY_DATABASE:
            return
        _INHERITED_STORES.append(inherited)
        try:
            store = SqliteAuditSink(inherited.path)
        except AuditUnavailable as error:
            self._failure = error
            return
        self._store = store
        self._inner = store


class AsyncOutboxAuditSink(ThreadedAuditSink):
    def __init__(
        self,
        log: LocalAuditLog,
        *,
        max_pending_bytes: int,
        max_pending: int = DEFAULT_MAX_PENDING,
        write_timeout: float | None = None,
        max_batch: int = DEFAULT_MAX_BATCH,
        max_delay: float = 0.0,
    ) -> None:
        self._outbox = OutboxAuditSink(log, max_pending_bytes=max_pending_bytes)
        super().__init__(
            self._outbox,
            max_pending=max_pending,
            write_timeout=write_timeout,
            max_batch=max_batch,
            max_delay=max_delay,
        )

    @property
    def path(self) -> Path:
        return self._outbox.path

    @property
    def max_pending_bytes(self) -> int:
        return self._outbox.max_pending_bytes

    def pending_bytes(self) -> int:
        return self._outbox.pending_bytes()
