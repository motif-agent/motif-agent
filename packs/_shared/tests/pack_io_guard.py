"""An audit hook: pack code outside the integration group raises only the audit events listed."""

import sys
import threading
from pathlib import Path
from types import FrameType
from typing import Any
from weakref import WeakKeyDictionary

PACKS = Path(__file__).resolve().parents[2]
INTEGRATION_PACKS = PACKS / "integration"
INTEGRATION = frozenset(
    path.name
    for path in INTEGRATION_PACKS.glob("*")
    if path.is_dir() and path.name != "__pycache__"
)
# Why: closed world; any event not listed is refused, so a new kind of I/O fails by default.
# Each entry is one a pure pack raised in `pytest packs`; none reads or changes the outside.
ALLOWED_EVENTS = frozenset(
    {
        # Why: an import inside a function (codecs load encodings.*); the import system's own
        # file reads run in importlib frames, which pass, and check_boundary limits the modules.
        "import",
        # Why: id() of an object; reprlib, pypdf and the hwpx and pdf readers track cycles by it.
        "builtins.id",
        # Why: logging finds its caller's file and line from the stack (pypdf logs warnings).
        "sys._getframe",
        "object.__getattr__",
        # Why: coverage installs its tracer in each new thread, also in one a pack started.
        "sys.settrace",
    }
)
# Why: asyncio.to_thread starts an executor worker; the worker's events then count as the pack's.
THREAD_STARTS = frozenset({"_thread.start_joinable_thread", "_thread.start_new_thread"})
PACK_MODULES = "tystio.packs."
IMPORT_MACHINERY = ("importlib", "zipimport")


class PackIOError(PermissionError):
    """A pack outside the integration group raised an audit event that is not listed."""


class Guard:
    active = False
    installed = False
    # Why: the hook reads frames, which raises audit events of its own.
    checking = threading.local()
    # Why: a thread a pure pack started runs work the pack handed it, as asyncio.to_thread does.
    started: WeakKeyDictionary[threading.Thread, str] = WeakKeyDictionary()


def guarded_pack(frame: FrameType | None) -> str | None:
    """The innermost pack module on the stack outside the integration group, or None."""
    # Why: an integration pack may do I/O, also through shared code; imports read files.
    found: str | None = None
    while frame is not None:
        name = frame.f_globals.get("__name__", "")
        if name.startswith(IMPORT_MACHINERY) or frame.f_code.co_filename.startswith("<frozen"):
            return None
        if name.startswith(PACK_MODULES):
            pack = name.split(".")[2]
            if pack in INTEGRATION:
                return None
            found = found or name
        if name == "threading" and frame.f_code.co_name == "run":
            # Why: work a thread runs for a pack; its start-up before run() is not the pack's.
            found = found or Guard.started.get(frame.f_locals["self"])
        frame = frame.f_back
    return found


def refuse_pack_io(event: str, arguments: tuple[Any, ...]) -> None:
    if not Guard.active or event in ALLOWED_EVENTS or getattr(Guard.checking, "busy", False):
        return
    Guard.checking.busy = True
    try:
        module = guarded_pack(sys._getframe(1))
    finally:
        Guard.checking.busy = False
    if module is None:
        return
    thread = getattr(arguments[0], "__self__", None) if event in THREAD_STARTS else None
    if isinstance(thread, threading.Thread):
        Guard.started[thread] = module
        return
    target = arguments[0] if arguments else ""
    raise PackIOError(
        f"pack_io_guard: {module} raised the audit event {event} ({target!r}), which is not "
        "in ALLOWED_EVENTS; a pack outside the integration group computes from its arguments only"
    )


def install() -> None:
    """Add the hook once per process; it stays, and acts only while Guard.active is set."""
    if not Guard.installed:
        sys.addaudithook(refuse_pack_io)
        Guard.installed = True
