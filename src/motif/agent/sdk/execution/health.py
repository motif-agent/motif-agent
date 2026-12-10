import os
from dataclasses import dataclass
from pathlib import Path

from motif.agent.core.effects.managed import ManagedEffect
from motif.agent.sdk.audit.emitter import AuditEmitter

MODULE = "sdk/execution/health.py"


@dataclass(frozen=True)
class RuntimeHealth:
    closed: bool
    open_runs: int
    journal_ok: bool
    audit_ok: bool
    audit_pending: int | None = None
    detail: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        return not self.closed and self.journal_ok and self.audit_ok


@dataclass(frozen=True)
class _AuditHealth:
    ok: bool
    pending: int | None
    detail: tuple[str, ...]


def _attribute_of(target: object, name: str) -> object:
    try:
        return getattr(target, name, None)
    except Exception:  # noqa: BLE001 -- an attribute that cannot be read is treated as absent
        return None


def _audit_path_writable(sink: object) -> bool:
    path = _attribute_of(sink, "path")
    if not isinstance(path, (str, os.PathLike)):
        return True
    target = Path(path)
    if target.exists():
        return target.is_file() and os.access(target, os.W_OK)
    parent = target.parent
    return parent.is_dir() and os.access(parent, os.W_OK | os.X_OK)


def _flag_of(target: object, name: str) -> bool:
    return _attribute_of(target, name) is True


def _audit_health(audit: AuditEmitter) -> _AuditHealth:
    sink = getattr(audit, "_sink", None)
    if sink is None:
        return _AuditHealth(ok=True, pending=None, detail=())
    detail: list[str] = []
    if _flag_of(sink, "failed"):
        detail.append("audit_failed")
    if _flag_of(sink, "closed"):
        detail.append("audit_closed")
    if not _audit_path_writable(sink):
        detail.append("audit_path_unwritable")
    queued = _attribute_of(sink, "pending")
    pending = queued if isinstance(queued, int) and not isinstance(queued, bool) else None
    return _AuditHealth(ok=not detail, pending=pending, detail=tuple(detail))


async def check_health(
    effects: ManagedEffect, audit: AuditEmitter, *, closed: bool, open_runs: int
) -> RuntimeHealth:
    """Reads the journal and the audit sink; a failing part is reported, not raised."""
    detail: list[str] = []
    journal_ok = True
    try:
        await effects.read_journal(lambda journal: journal.unfinished())
    except Exception as error:  # noqa: BLE001 -- health reports a failing journal instead of raising
        journal_ok = False
        detail.append(f"journal_unavailable:{type(error).__name__}")
    sink = _audit_health(audit)
    detail.extend(sink.detail)
    if closed:
        detail.append("runtime_closed")
    return RuntimeHealth(
        closed=closed,
        open_runs=open_runs,
        journal_ok=journal_ok,
        audit_ok=sink.ok,
        audit_pending=sink.pending,
        detail=tuple(detail),
    )


__all__ = ["RuntimeHealth"]
