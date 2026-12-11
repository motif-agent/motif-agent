"""A verifier that recomputes a released retention judgment; ``field`` is a dotted path to it."""

from collections.abc import Iterator, Sequence
from typing import Any

from motif.agent.packkit import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult
from motif.packs.privacy import retention

MODULE = "packs/privacy/verifiers.py"
FIELDS = ("starts", "on", "purpose_ended", "obligation", "until", "applied")


class _Unreadable(Exception):
    def __init__(self, diagnostic: Diagnostic, verdict: Verdict) -> None:
        super().__init__(diagnostic.code)
        self.diagnostic = diagnostic
        self.verdict = verdict


def _located(released: Any, field: str | None) -> Any:
    if field is None:
        return released
    value = released
    for key in field.split("."):
        if not isinstance(value, dict) or key not in value:
            raise _Unreadable(Diagnostic("field_missing", field), Verdict.UNKNOWN)
        value = value[key]
    return value


class RetentionVerifier:
    """Recomputes ``obligation``, ``until`` and ``applied`` from the released inputs."""

    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str | None = None,
        verifier_id: str = "retention-obligation",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        try:
            released = _located(subject.value, self._field)
            found = list(self._problems(released))
        except _Unreadable as unreadable:
            return VerificationResult(unreadable.verdict, (unreadable.diagnostic,))
        if not found:
            return VerificationResult(Verdict.PASS)
        return VerificationResult(Verdict.FAIL, tuple(found))

    def _checked(self, released: Any) -> dict[str, Any]:
        if not isinstance(released, dict):
            raise self._invalid("", "must be an object")
        for key in FIELDS:
            if key not in released:
                raise _Unreadable(Diagnostic("field_missing", self._target(key)), Verdict.UNKNOWN)
        applied = released["applied"]
        if not isinstance(applied, list) or not all(isinstance(item, str) for item in applied):
            raise self._invalid("applied", "must be a list of rule ids")
        for key in ("obligation", "until"):
            if released[key] is not None and not isinstance(released[key], str):
                raise self._invalid(key, "must be text or null")
        return released

    def _problems(self, given: Any) -> Iterator[Diagnostic]:
        at = self._target
        released = self._checked(given)
        applied = released["applied"]
        try:
            expected = retention.evaluate(
                released["starts"], released["on"], purpose_ended=released["purpose_ended"]
            )
        except ValueError as error:
            raise self._invalid("", str(error)) from None
        until = None if expected.until is None else expected.until.isoformat()
        if released["obligation"] != expected.obligation.value:
            yield Diagnostic(
                "obligation_mismatch", at("obligation"), f"expected {expected.obligation}"
            )
        if released["until"] != until:
            yield Diagnostic("until_mismatch", at("until"), f"expected {until}")
        if tuple(applied) != expected.applied:
            yield Diagnostic(
                "applied_mismatch", at("applied"), f"expected {list(expected.applied)}"
            )

    def _invalid(self, path: str, detail: str) -> _Unreadable:
        return _Unreadable(Diagnostic("field_invalid", self._target(path), detail), Verdict.FAIL)

    def _target(self, path: str) -> str:
        if self._field is None:
            return path
        return f"{self._field}.{path}" if path else self._field


__all__ = ["RetentionVerifier"]
