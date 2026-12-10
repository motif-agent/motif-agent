import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from motif.agent.core.audit import AuditSink
from motif.agent.core.effects.journal import EffectJournal
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.mediation.permission import PrincipalDirectory
from motif.agent.core.policy.holder import PolicyHolder
from motif.agent.core.signing import SignatureVerifier, Signer
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.security.config import (
    ENVIRONMENT_VARIABLE,
    PRODUCTION,
    SecurityConfigurationError,
    SecurityPosture,
    production_environment,
)

if TYPE_CHECKING:
    from motif.agent.ext.integrations.otel.bridge import OtelBridge

MODULE = "app/posture.py"
DEVELOPMENT_BANNER = "[motif] development posture: not a production protection level"
DEVELOPMENT_AUDIT_PATH = ".motif/audit.jsonl"
LOCAL_HINT = "for local work use App.development()"

Mode = Literal["enforce", "report"]
MODES: tuple[str, ...] = ("enforce", "report")


class PostureRefused(SecurityConfigurationError): ...


@dataclass(frozen=True)
class TraceSetup:
    bridge: "OtelBridge | None" = None
    path: Path | None = None


@dataclass(frozen=True)
class SigningKeys:
    receipt_signer: Signer = field(repr=False)
    receipt_verifier: SignatureVerifier
    label_signer: Signer | None = field(default=None, repr=False)
    label_verifier: SignatureVerifier | None = None

    def __post_init__(self) -> None:
        if (self.label_signer is None) != (self.label_verifier is None):
            raise PostureRefused(
                f"{MODULE}: keys: label_signer and label_verifier must be given together"
            )

    def security_fields(self) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "receipt_signer": self.receipt_signer,
            "receipt_verifier": self.receipt_verifier,
        }
        if self.label_signer is not None:
            fields["label_signer"] = self.label_signer
            fields["label_verifier"] = self.label_verifier
        return fields


@dataclass(frozen=True)
class AppSettings:
    posture: SecurityPosture
    mode: Mode
    audit: AuditSink | None
    audit_path: Path | None
    journal: EffectJournal | None
    policy: PolicyHolder | None
    principals: PrincipalDirectory | None
    keys: SigningKeys | None
    runtime_options: Mapping[str, Any]
    security_options: Mapping[str, Any]
    require: frozenset[str]
    revisable: frozenset[str]
    summary: bool
    trace: TraceSetup = field(default_factory=TraceSetup)

    @property
    def development(self) -> bool:
        return self.posture is SecurityPosture.DEVELOPMENT


def require_not_production() -> None:
    if production_environment():
        raise PostureRefused(
            f"{MODULE}: development: {ENVIRONMENT_VARIABLE}={PRODUCTION} does not allow "
            "App.development(); use App.secure(...)"
        )


def require_mode(mode: str) -> Mode:
    if mode not in MODES:
        raise SdkError(f"{MODULE}: mode: '{mode}' must be one of {list(MODES)}")
    return "report" if mode == "report" else "enforce"


def _audit_of(audit: object, *, development: bool) -> tuple[AuditSink | None, Path | None]:
    if audit is None:
        return None, None
    if isinstance(audit, str | os.PathLike):
        if not development:
            raise PostureRefused(
                f"{MODULE}: audit: an AuditSink object is required in the secure posture "
                "(for example JsonlAuditSink(path))"
            )
        from motif.agent.ext.audit.jsonl import JsonlAuditSink

        path = Path(audit)
        path.parent.mkdir(parents=True, exist_ok=True)
        return JsonlAuditSink(path), path
    if not callable(getattr(audit, "append", None)):
        raise SdkError(f"{MODULE}: audit: {audit!r} is not an AuditSink (no append method)")
    location = getattr(audit, "path", None)
    return cast(AuditSink, audit), Path(location) if isinstance(
        location, str | os.PathLike
    ) else None


def development_settings(
    *,
    audit: object,
    journal: EffectJournal | None,
    mode: Mode,
    require: Iterable[str],
    revisable: Iterable[str],
    runtime_options: Mapping[str, Any] | None,
    summary: bool,
) -> AppSettings:
    require_not_production()
    sink, path = _audit_of(audit, development=True)
    return AppSettings(
        posture=SecurityPosture.DEVELOPMENT,
        mode=require_mode(mode),
        audit=sink,
        audit_path=path,
        journal=journal,
        policy=None,
        principals=None,
        keys=None,
        runtime_options=dict(runtime_options or {}),
        security_options={},
        require=frozenset(require),
        revisable=frozenset(revisable),
        summary=summary,
    )


def secure_settings(
    *,
    policy: PolicyHolder | None,
    principals: PrincipalDirectory | None,
    keys: SigningKeys | None,
    audit: object,
    journal: EffectJournal | None,
    mode: Mode,
    runtime_options: Mapping[str, Any] | None,
    security_options: Mapping[str, Any] | None,
    summary: bool,
) -> AppSettings:
    missing = [
        name
        for name, value in (
            ("policy", policy),
            ("principals", principals),
            ("keys", keys),
            ("audit", audit),
            ("journal", journal),
        )
        if value is None
    ]
    if missing:
        raise PostureRefused(
            f"{MODULE}: secure: the secure posture is missing {', '.join(missing)}; {LOCAL_HINT}"
        )
    if require_mode(mode) == "report":
        raise PostureRefused(
            f"{MODULE}: mode: 'report' (record-only release) is for development; the secure "
            "posture only accepts 'enforce'"
        )
    if isinstance(journal, InMemoryJournal):
        raise PostureRefused(
            f"{MODULE}: journal: an in-memory journal loses open effects on restart; use a "
            "durable journal (for example FileEffectJournal)"
        )
    sink, path = _audit_of(audit, development=False)
    return AppSettings(
        posture=SecurityPosture.SECURE,
        mode="enforce",
        audit=sink,
        audit_path=path,
        journal=journal,
        policy=policy,
        principals=principals,
        keys=keys,
        runtime_options=dict(runtime_options or {}),
        security_options=dict(security_options or {}),
        require=frozenset(),
        revisable=frozenset(),
        summary=summary,
    )
