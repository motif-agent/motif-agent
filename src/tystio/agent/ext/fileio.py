import errno
import os
import secrets
import stat
import time
from collections.abc import Callable
from pathlib import Path

MODULE = "ext/fileio.py"

try:
    import fcntl
except ImportError:  # pragma: no cover
    raise ImportError(f"{MODULE}: fcntl: file persistence requires a POSIX platform") from None

OWNER_ONLY_MODE = 0o600
OWNER_ONLY_DIRECTORY = 0o700
NO_FOLLOW = getattr(os, "O_NOFOLLOW", 0)
OWNED_OPEN_FLAGS = NO_FOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
OPEN_ATTEMPTS = 3
TEMPORARY_NAME_BYTES = 16
GROUP_AND_OTHER_BITS = 0o077
LOCK_POLL_SECONDS = 0.005
TAIL_SCAN_BYTES = 64 * 1024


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


class NotOwnFile(OSError):
    """The path is a symbolic link or not a regular, singly linked file of this user."""


def _foreign_reason(descriptor: int) -> str | None:
    status = os.fstat(descriptor)
    if not stat.S_ISREG(status.st_mode):
        return "is not a regular file"
    if status.st_uid != os.geteuid():
        return f"belongs to user {status.st_uid}, not to user {os.geteuid()}"
    if status.st_nlink != 1:
        return f"has {status.st_nlink} hard links, exactly 1 is expected"
    return None


def _open_unlinked(path: Path, flags: int) -> int:
    try:
        return os.open(path, flags | OWNED_OPEN_FLAGS, OWNER_ONLY_MODE)
    except OSError as error:
        if NO_FOLLOW and error.errno in (errno.ELOOP, errno.EMLINK):
            raise NotOwnFile(f"{path}: is a symbolic link, which is not followed") from error
        raise


def open_owned(path: Path, flags: int) -> int:
    """Open this user's own regular file, never through a link unless O_NOFOLLOW is missing."""
    descriptor = _open_unlinked(path, flags)
    try:
        reason = _foreign_reason(descriptor)
    except BaseException:
        os.close(descriptor)
        raise
    if reason is not None:
        os.close(descriptor)
        raise NotOwnFile(f"{path}: {reason}")
    return descriptor


def open_regular(path: Path) -> int:
    """Open a regular file of any owner for reading, never through a link at the path."""
    descriptor = _open_unlinked(path, os.O_RDONLY)
    try:
        regular = stat.S_ISREG(os.fstat(descriptor).st_mode)
    except BaseException:
        os.close(descriptor)
        raise
    if not regular:
        os.close(descriptor)
        raise NotOwnFile(f"{path}: is not a regular file")
    return descriptor


def open_or_create_owned(path: Path, flags: int) -> tuple[int, bool]:
    """Like open_owned for a file that may not exist yet; the flag tells whether it was created."""
    for _ in range(OPEN_ATTEMPTS):
        try:
            return open_owned(path, flags | os.O_CREAT | os.O_EXCL), True
        except FileExistsError:
            pass
        try:
            return open_owned(path, flags), False
        except FileNotFoundError:
            continue
    raise NotOwnFile(f"{path}: kept appearing and vanishing while it was opened")


def read_owned(path: Path) -> bytes:
    """Read this user's own regular file whole, without following a link at the path."""
    with os.fdopen(open_owned(path, os.O_RDONLY), "rb") as handle:
        return handle.read()


def make_owner_only_directory(directory: Path) -> None:
    """Create the directory and its missing parents for the owner only; existing ones are kept."""
    try:
        os.mkdir(directory, OWNER_ONLY_DIRECTORY)
    except FileExistsError:
        if not directory.is_dir():
            raise
    except FileNotFoundError:
        if directory.parent == directory:
            raise
        make_owner_only_directory(directory.parent)
        make_owner_only_directory(directory)


def append_owned(
    path: Path,
    data: bytes,
    *,
    durable: bool,
    lock_seconds: float | None = None,
    line_end: bytes | None = None,
    is_whole_line: Callable[[bytes], bool] | None = None,
    tighten_exposed: bool = False,
) -> None:
    """Append to an owner-only file; a torn last line ``is_whole_line`` rejects is cut off first."""
    descriptor, created = open_or_create_owned(path, os.O_RDWR | os.O_APPEND)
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
                start = _last_line_start(descriptor, size, line_end)
                fragment = os.pread(descriptor, size - start, start)
                if is_whole_line is None or is_whole_line(fragment):
                    data = line_end + data
                else:
                    os.ftruncate(descriptor, start)
                    size = start
        try:
            write_fully(descriptor, data)
            if durable:
                os.fsync(descriptor)
        except OSError:
            _truncate_quietly(descriptor, size)
            raise
    finally:
        os.close(descriptor)


def _last_line_start(descriptor: int, size: int, line_end: bytes) -> int:
    end = size
    while end > 0:
        begin = max(0, end - TAIL_SCAN_BYTES)
        chunk = os.pread(descriptor, end - begin + len(line_end) - 1, begin)[: size - begin]
        found = chunk.rfind(line_end)
        if found != -1:
            return begin + found + len(line_end)
        end = begin
    return 0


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


__all__ = [
    "OWNER_ONLY_DIRECTORY",
    "AppendRefused",
    "NotOwnFile",
    "append_owned",
    "fsync_directory",
    "group_or_other_access",
    "lock_exclusive",
    "lock_exclusive_within",
    "lock_shared",
    "make_owner_only_directory",
    "open_or_create_owned",
    "open_owned",
    "open_regular",
    "read_owned",
    "replace_file",
    "write_fully",
]
