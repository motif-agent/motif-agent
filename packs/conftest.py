"""Pack tests: code of a pack outside the integration group opens no file, socket or process."""

from collections.abc import Iterator

import pytest

from pack_io_guard import Guard, install

install()


@pytest.fixture(autouse=True)
def pack_code_does_no_io() -> Iterator[None]:
    Guard.active = True
    try:
        yield
    finally:
        Guard.active = False
