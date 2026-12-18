import copy
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self

from motif.agent.kernel.checks import require_nonempty_text
from motif.agent.kernel.digest import snapshot_of
from motif.agent.kernel.principal import PrincipalContext
from motif.agent.kernel.receipts import Diagnostic
from motif.agent.kernel.release import ReleaseDecision, ReleaseResult
from motif.agent.platform.ids import new_id
from motif.agent.ports.audit import AuditSink
from motif.agent.ports.verification import Verifier
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.development import development_release
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.execution.receipts import verify_dimensions
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from motif.agent.sdk.execution.runtime import Runtime, services_of
from motif.agent.sdk.execution.sync_loop import SyncLoop
from motif.agent.sdk.profile import Profile

MODULE = "sdk/release/gate.py"

GATE_LAYER = "output-gate"
GATE_ENTRY = "output_gate"


class GateMode(StrEnum):
    ENFORCE = "enforce"
    REPORT = "report"


def require_gate_mode(mode: object) -> GateMode:
    if type(mode) is not GateMode:
        raise SdkError(f"{MODULE}: mode: must be a GateMode member, got {mode!r}")
    return mode


@dataclass(frozen=True)
class GateResult:
    decision: ReleaseDecision
    judged: ReleaseDecision
    reason: str
    diagnostics: tuple[Diagnostic, ...]
    run_id: str
    enforced: bool
    value: Any | None
    release: ReleaseResult

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "run_id", self.run_id)

    @property
    def released(self) -> bool:
        return self.decision is ReleaseDecision.RELEASE


class OutputGate:
    def __init__(
        self,
        *,
        verifiers: Sequence[Verifier] = (),
        require: Iterable[str] | None = None,
        revisable: Iterable[str] = (),
        human_review: Iterable[str] = (),
        mode: GateMode = GateMode.ENFORCE,
        audit: AuditSink | None = None,
        normalize: Callable[[Any], Any] | None = None,
        runtime: Runtime | None = None,
        profile: Profile | None = None,
    ) -> None:
        """``profile`` configures the verifiers, as ``Runtime.local(profile=)`` does."""
        require_gate_mode(mode)
        self._normalize = normalize
        self._owns_runtime = runtime is None
        self._sync = SyncLoop("OutputGate")
        if runtime is not None:
            _refuse_with_runtime(
                verifiers=bool(verifiers),
                require=require is not None,
                revisable=bool(tuple(revisable)),
                human_review=bool(tuple(human_review)),
                audit=audit is not None,
                mode=mode is not GateMode.ENFORCE,
                profile=profile is not None,
            )
            self._runtime = runtime
            return
        self._runtime = _gate_runtime(
            verifiers, require, revisable, human_review, mode=mode, audit=audit, profile=profile
        )

    @property
    def runtime(self) -> Runtime:
        return self._runtime

    async def aclose(self) -> None:
        """Closes the runtime the gate built; a runtime passed in is left to its owner."""
        self._sync.require_own_loop("aclose")
        if self._owns_runtime:
            await self._runtime.aclose()

    def close(self) -> None:
        """Closes the gate from synchronous code, on the loop its synchronous checks used."""
        self._sync.close(self.aclose)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def acheck(
        self,
        value: Any,
        *,
        evidence: Sequence[Any] = (),
        run_id: str | None = None,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
    ) -> GateResult:
        runtime = self._runtime
        external_id = run_id or new_id()
        checked = _copy_of(value)
        subject = self._normalized(value)
        documents = [self._normalized(item) for item in evidence]
        dimensions = sorted(runtime.release_policy.referenced_dimensions)
        async with services_of(runtime).run_scope(
            external_id, principal, DEFAULT_CLOSING_SECONDS, entry=GATE_ENTRY
        ) as ctx:
            frame = frame_of(ctx)
            with frame.lease():
                await verify_dimensions(frame, dimensions, subject, documents)
            result = await ctx.release(subject, documents)
        released = result.decision is ReleaseDecision.RELEASE
        return GateResult(
            decision=result.decision,
            judged=result.unenforced or result.decision,
            reason=result.reason,
            diagnostics=result.diagnostics,
            run_id=external_id,
            enforced=result.unenforced is None,
            value=self._released_value(checked, result) if released else None,
            release=result,
        )

    def check(
        self,
        value: Any,
        *,
        evidence: Sequence[Any] = (),
        run_id: str | None = None,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
    ) -> GateResult:
        return self._sync.run(
            "check",
            "await acheck(...)",
            lambda: self.acheck(value, evidence=evidence, run_id=run_id, principal=principal),
        )

    def _released_value(self, checked: Any, result: ReleaseResult) -> Any:
        try:
            same = snapshot_of(self._normalized(checked)).content == result.content
        except Exception:  # noqa: BLE001 -- a value that cannot be snapshotted is released as recorded
            same = False
        return checked if same else result.value

    def _normalized(self, value: Any) -> Any:
        return value if self._normalize is None else self._normalize(value)


def _copy_of(value: Any) -> Any:
    try:
        return copy.deepcopy(value)
    except Exception:  # noqa: BLE001 -- a value that cannot be copied is passed as is
        return value


def _refuse_with_runtime(**given: bool) -> None:
    conflicting = sorted(name for name, present in given.items() if present)
    if conflicting:
        raise SdkError(
            f"{MODULE}: runtime: {', '.join(conflicting)} come from the given runtime; "
            "configure them there instead"
        )


def _gate_runtime(
    verifiers: Sequence[Verifier],
    require: Iterable[str] | None,
    revisable: Iterable[str],
    human_review: Iterable[str],
    *,
    mode: GateMode,
    audit: AuditSink | None,
    profile: Profile | None,
) -> Runtime:
    if not verifiers:
        raise SdkError(f"{MODULE}: verifiers: at least one verifier is required")
    provided = frozenset(v.dimension_id for v in verifiers)
    required = provided if require is None else frozenset(require)
    if not required:
        raise SdkError(f"{MODULE}: require: must name at least one dimension")
    missing = sorted(required - provided)
    if missing:
        raise SdkError(
            f"{MODULE}: require: no verifier for {', '.join(missing)}; "
            "release would always stop at missing_receipt"
        )
    release = development_release(
        (),
        verifiers,
        require=required,
        revisable=frozenset(revisable),
        human_review=frozenset(human_review),
        enforce=mode is GateMode.ENFORCE,
        layer_name=GATE_LAYER,
    )
    return Runtime.local(
        registry=release.registry,
        verifiers=verifiers,
        policy_layers=[release.layer],
        security=release.security,
        audit=audit,
        profile=profile,
    )


__all__ = [
    "GateMode",
    "GateResult",
    "OutputGate",
    "require_gate_mode",
]
