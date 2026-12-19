import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from tystio.agent._internal.runtime.policy.holder import PolicyHolder
from tystio.agent.kernel.permission import PrincipalDirectory
from tystio.agent.kernel.signing import SignatureVerifier, Signer
from tystio.agent.ports.audit import AuditSink
from tystio.agent.ports.journal import EffectJournal
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.release.gate import GateMode
from tystio.agent.sdk.security.config import SecurityConfigurationError, SecurityPosture

if TYPE_CHECKING:
    from tystio.agent.ext.integrations.otel.bridge import OtelBridge

MODULE = "app/posture.py"
DEVELOPMENT_BANNER = "[tystio] development posture: not a production protection level"
DEVELOPMENT_AUDIT_PATH = ".tystio/audit.jsonl"
LOCAL_HINT = "for local work use App.development()"

Mode = Literal["enforce", "report"]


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
    mode: GateMode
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


def require_mode(mode: str) -> GateMode:
    try:
        return GateMode(mode)
    except ValueError:
        raise SdkError(
            f"{MODULE}: mode: '{mode}' must be one of {[member.value for member in GateMode]}"
        ) from None


def _audit_of(audit: object, *, development: bool) -> tuple[AuditSink | None, Path | None]:
    if audit is None:
        return None, None
    if isinstance(audit, str | os.PathLike):
        if not development:
            raise PostureRefused(
                f"{MODULE}: audit: an AuditSink object is required in the secure posture "
                "(for example JsonlAuditSink(path))"
            )
        from tystio.agent.ext.audit.jsonl import JsonlAuditSink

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
    if require_mode(mode) is GateMode.REPORT:
        raise PostureRefused(
            f"{MODULE}: mode: 'report' (record-only release) is for development; the secure "
            "posture only accepts 'enforce'"
        )
    sink, path = _audit_of(audit, development=False)
    return AppSettings(
        posture=SecurityPosture.SECURE,
        mode=GateMode.ENFORCE,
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
