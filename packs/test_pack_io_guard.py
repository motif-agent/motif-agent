import asyncio
import gc
import logging
import marshal
import os
import shutil
import socket
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from pack_io_guard import ALLOWED_EVENTS, INTEGRATION, PackIOError

PURE = "motif.packs.en.example"


def run_as(module: str, source: str, **names: object) -> dict[str, Any]:
    namespace: dict[str, Any] = {"__name__": module, **names}
    exec(compile(source, "<pack>", "exec"), namespace)
    return namespace


def test_a_pure_pack_may_not_open_a_file(tmp_path: Path) -> None:
    target = tmp_path / "x"
    with pytest.raises(PackIOError, match="motif.packs.en.example raised the audit event open"):
        run_as(PURE, "open(target, 'w')", target=target)
    assert not target.exists()


def test_a_pure_pack_may_not_reach_the_network() -> None:
    with pytest.raises(PackIOError, match="audit event socket"):
        run_as(PURE, "socket.create_connection(('127.0.0.1', 9))", socket=socket)


@pytest.mark.parametrize(
    ("source", "event"),
    [
        ("os.remove(target)", "os.remove"),
        ("os.rename(target, target.with_name('y'))", "os.rename"),
        ("os.mkdir(target.with_name('made'))", "os.mkdir"),
        ("os.rmdir(target.with_name('kept'))", "os.rmdir"),
        ("os.listdir(target.parent)", "os.listdir"),
        ("list(os.scandir(target.parent))", "os.scandir"),
        ("os.chmod(target, 0o600)", "os.chmod"),
        ("os.truncate(target, 0)", "os.truncate"),
        ("os.link(target, target.with_name('hard'))", "os.link"),
        ("os.symlink(target, target.with_name('soft'))", "os.symlink"),
        ("shutil.rmtree(target.with_name('kept'))", "shutil.rmtree"),
        ("sqlite3.connect(target.with_name('db'))", "sqlite3.connect"),
    ],
)
def test_a_pure_pack_may_not_change_or_list_the_file_system(
    tmp_path: Path, source: str, event: str
) -> None:
    target = tmp_path / "x"
    target.write_text("kept")
    (tmp_path / "kept").mkdir()
    with pytest.raises(PackIOError, match=f"audit event {event}"):
        run_as(PURE, source, target=target, os=os, shutil=shutil, sqlite3=sqlite3)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["kept", "x"]
    assert target.read_text() == "kept"


@pytest.mark.parametrize(
    ("source", "event"),
    [
        ("socket.getaddrinfo('localhost', 9)", "socket.getaddrinfo"),
        ("compile('1', '<x>', 'eval')", "compile"),
        ("exec(code)", "exec"),
        ("marshal.loads(data)", "marshal.loads"),
        ("time.sleep(0)", "time.sleep"),
        ("gc.get_referrers(target)", "gc.get_referrers"),
        ("sys.setprofile(None)", "sys.setprofile"),
    ],
)
def test_a_pure_pack_may_raise_no_event_that_is_not_listed(source: str, event: str) -> None:
    assert event not in ALLOWED_EVENTS
    names = {"socket": socket, "marshal": marshal, "time": time, "gc": gc, "sys": sys}
    code, data = compile("1", "<x>", "eval"), marshal.dumps(1)
    with pytest.raises(PackIOError, match=f"audit event {event} "):
        run_as(PURE, source, target=object(), code=code, data=data, **names)


def test_work_a_pure_pack_hands_to_a_thread_counts_as_its_own(tmp_path: Path) -> None:
    target = tmp_path / "x"
    source = "with Pool(1) as pool:\n    pool.submit(open, target, 'w').result()"
    with pytest.raises(PackIOError, match="motif.packs.en.example raised the audit event open"):
        run_as(PURE, source, Pool=ThreadPoolExecutor, target=target)
    assert not target.exists()


async def test_a_pure_pack_may_not_open_a_file_through_asyncio_to_thread(tmp_path: Path) -> None:
    target = tmp_path / "x"
    source = "async def run():\n    await asyncio.to_thread(open, target, 'w')"
    run = run_as(PURE, source, asyncio=asyncio, target=target)["run"]
    with pytest.raises(PackIOError, match="audit event open"):
        await run()
    assert not target.exists()


def test_listed_events_pass(caplog: pytest.LogCaptureFixture) -> None:
    run_as(PURE, "id(target)\nlogging.getLogger('pack').warning('w')", target=1, logging=logging)
    assert caplog.messages == ["w"]


def test_an_integration_pack_and_the_tests_themselves_may(tmp_path: Path) -> None:
    assert INTEGRATION
    integration = f"motif.packs.{sorted(INTEGRATION)[0]}.transport"
    run_as(integration, "open(target, 'w').close()", target=tmp_path / "a")
    (tmp_path / "b").write_text("tests may write files")
    assert (tmp_path / "a").exists()
