import os
from dataclasses import dataclass
from pathlib import Path

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent.sdk.audit.emitter import AuditEmitter

MODULE = "sdk/execution/health.py"


@dataclass(frozen=True)
class RuntimeHealth:
    closed: bool
    open_runs: int
    journal_ok: bool
    audit_ok: bool
    audit_pending: int | None = None
    stalled_effects: int = 0
    detail: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        return not self.closed and self.journal_ok and self.audit_ok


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


def _audit_detail(sink: object) -> list[str]:
    detail: list[str] = []
    if _flag_of(sink, "failed"):
        detail.append("audit_failed")
    if _flag_of(sink, "closed"):
        detail.append("audit_closed")
    if not _audit_path_writable(sink):
        detail.append("audit_path_unwritable")
    return detail


async def check_health(
    effects: ManagedEffect, audit: AuditEmitter, *, closed: bool, open_runs: int
) -> RuntimeHealth:
    """Reads the journal and the audit sink; a failing part is reported, not raised."""
    detail: list[str] = []
    journal_ok = True
    stalled: tuple[str, ...] = ()
    try:
        stalled = await effects.stalled()
    except Exception as error:  # noqa: BLE001 -- health reports a failing journal instead of raising
        journal_ok = False
        detail.append(f"journal_unavailable:{type(error).__name__}")
    if stalled:
        detail.append(f"effects_stalled:{len(stalled)}")
    sink = audit.sink
    audit_detail = _audit_detail(sink)
    queued = _attribute_of(sink, "pending")
    detail.extend(audit_detail)
    if closed:
        detail.append("runtime_closed")
    return RuntimeHealth(
        closed=closed,
        open_runs=open_runs,
        journal_ok=journal_ok,
        audit_ok=not audit_detail,
        audit_pending=queued if isinstance(queued, int) and not isinstance(queued, bool) else None,
        stalled_effects=len(stalled),
        detail=tuple(detail),
    )


__all__ = ["RuntimeHealth"]
