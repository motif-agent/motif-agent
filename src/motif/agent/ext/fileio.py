import os
import secrets
import stat
import time
from pathlib import Path

MODULE = "ext/fileio.py"

try:
    import fcntl
except ImportError:  # pragma: no cover
    raise ImportError(f"{MODULE}: fcntl: file persistence requires a POSIX platform") from None

OWNER_ONLY_MODE = 0o600
TEMPORARY_NAME_BYTES = 16
GROUP_AND_OTHER_BITS = 0o077
LOCK_POLL_SECONDS = 0.005


def lock_exclusive(descriptor: int, *, wait: bool) -> None:
    operation = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB
    fcntl.flock(descriptor, operation)


def lock_exclusive_within(descriptor: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(LOCK_POLL_SECONDS)


def lock_shared(descriptor: int) -> None:
    fcntl.flock(descriptor, fcntl.LOCK_SH)


def write_fully(descriptor: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(descriptor, view)
        view = view[written:]


def group_or_other_access(descriptor: int) -> str | None:
    mode = stat.S_IMODE(os.fstat(descriptor).st_mode)
    if mode & GROUP_AND_OTHER_BITS:
        return f"file mode {mode:o} is open to group or others"
    return None


class AppendRefused(OSError):
    """An append that wrote nothing: the lock stayed busy or the file is open to others."""


def append_owned(
    path: Path,
    data: bytes,
    *,
    durable: bool,
    lock_seconds: float | None = None,
    line_end: bytes | None = None,
    tighten_exposed: bool = False,
) -> None:
    """Append to an owner-only file, first ending a torn last line; a failed write is undone."""
    created = not path.exists()
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, OWNER_ONLY_MODE)
    try:
        if lock_seconds is not None and not lock_exclusive_within(descriptor, lock_seconds):
            raise AppendRefused(f"another writer held the lock for {lock_seconds:g}s")
        exposure = group_or_other_access(descriptor)
        if exposure is not None and tighten_exposed:
            os.fchmod(descriptor, OWNER_ONLY_MODE)
        elif exposure is not None:
            raise AppendRefused(exposure)
        if created and durable:
            fsync_directory(path.resolve().parent)
        size = os.fstat(descriptor).st_size
        if line_end and size >= len(line_end):
            if os.pread(descriptor, len(line_end), size - len(line_end)) != line_end:
                data = line_end + data
        try:
            write_fully(descriptor, data)
            if durable:
                os.fsync(descriptor)
        except OSError:
            _truncate_quietly(descriptor, size)
            raise
    finally:
        os.close(descriptor)


def _truncate_quietly(descriptor: int, size: int) -> None:
    try:
        os.ftruncate(descriptor, size)
        os.fsync(descriptor)
    except OSError:
        return


def fsync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def replace_file(path: Path, data: bytes, temporary_prefix: str) -> None:
    temporary = path.with_name(f"{temporary_prefix}{secrets.token_hex(TEMPORARY_NAME_BYTES)}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, OWNER_ONLY_MODE)
    try:
        try:
            write_fully(descriptor, data)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    fsync_directory(path.parent)
