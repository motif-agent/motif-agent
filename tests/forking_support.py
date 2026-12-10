import os
import signal
import time
from collections.abc import Callable

import pytest

CHILD_TIMEOUT_SECONDS = 30.0
FORKING = pytest.mark.filterwarnings(
    r"ignore:This process \(pid=\d+\) is multi-threaded, use of fork\(\):DeprecationWarning"
)


def _collect(pid: int, reader: int) -> str:
    try:
        deadline = time.monotonic() + CHILD_TIMEOUT_SECONDS
        while os.waitpid(pid, os.WNOHANG)[0] == 0:
            if time.monotonic() > deadline:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
                pytest.fail("the forked child did not finish in time")
            time.sleep(0.01)
        return os.read(reader, 65536).decode("utf-8")
    finally:
        os.close(reader)


def in_forked_child(work: Callable[[], str]) -> str:
    reader, writer = os.pipe()
    pid = os.fork()
    if pid == 0:
        status = 1
        try:
            os.close(reader)
            os.write(writer, work().encode("utf-8"))
            status = 0
        except BaseException as error:
            os.write(writer, f"child failed: {error!r}".encode())
        finally:
            os._exit(status)
    os.close(writer)
    return _collect(pid, reader)
