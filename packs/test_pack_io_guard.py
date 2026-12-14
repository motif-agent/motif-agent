import socket
from pathlib import Path

import pytest

from pack_io_guard import INTEGRATION, PackIOError

PURE = "motif.packs.en.example"


def run_as(module: str, source: str, **names: object) -> None:
    exec(compile(source, "<pack>", "exec"), {"__name__": module, **names})


def test_a_pure_pack_may_not_open_a_file(tmp_path: Path) -> None:
    target = tmp_path / "x"
    with pytest.raises(PackIOError, match="motif.packs.en.example raised the audit event open"):
        run_as(PURE, "open(target, 'w')", target=target)
    assert not target.exists()


def test_a_pure_pack_may_not_reach_the_network() -> None:
    with pytest.raises(PackIOError, match="audit event socket"):
        run_as(PURE, "socket.create_connection(('127.0.0.1', 9))", socket=socket)


def test_an_integration_pack_and_the_tests_themselves_may(tmp_path: Path) -> None:
    assert INTEGRATION
    integration = f"motif.packs.{sorted(INTEGRATION)[0]}.transport"
    run_as(integration, "open(target, 'w').close()", target=tmp_path / "a")
    (tmp_path / "b").write_text("tests may write files")
    assert (tmp_path / "a").exists()
