"""An audit hook: pack code outside the integration group opens no file, socket or process."""

import sys
from pathlib import Path
from types import FrameType
from typing import Any

PACKS = Path(__file__).resolve().parents[2]
INTEGRATION_PACKS = PACKS / "integration"
INTEGRATION = frozenset(
    path.name
    for path in INTEGRATION_PACKS.glob("*")
    if path.is_dir() and path.name != "__pycache__"
)
# Why: every os.* audit event touches the file system, a process or the environment.
GUARDED = (
    "open",
    "os.",
    "shutil.",
    "pathlib.",
    "glob.",
    "tempfile.",
    "fcntl.",
    "mmap.",
    "dbm.",
    "sqlite3.",
    "ctypes.",
    "socket.",
    "ssl.",
    "http.client.",
    "urllib.",
    "ftplib.",
    "smtplib.",
    "poplib.",
    "imaplib.",
    "nntplib.",
    "telnetlib.",
    "webbrowser.",
    "subprocess.",
    "pty.",
    "signal.",
    "resource.",
    "syslog.",
    "_winapi.",
    "msvcrt.",
    "winreg.",
)
PACK_MODULES = "motif.packs."
IMPORT_MACHINERY = ("importlib", "zipimport")


class PackIOError(PermissionError):
    """A pack outside the integration group reached for a file, socket or process."""


class Guard:
    active = False
    installed = False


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
        frame = frame.f_back
    return found


def refuse_pack_io(event: str, arguments: tuple[Any, ...]) -> None:
    if not Guard.active or not event.startswith(GUARDED):
        return
    module = guarded_pack(sys._getframe(1))
    if module is not None:
        target = arguments[0] if arguments else ""
        raise PackIOError(
            f"pack_io_guard: {module} raised the audit event {event} ({target!r}); a pack "
            "outside the integration group computes from its arguments only"
        )


def install() -> None:
    """Add the hook once per process; it stays, and acts only while Guard.active is set."""
    if not Guard.installed:
        sys.addaudithook(refuse_pack_io)
        Guard.installed = True
