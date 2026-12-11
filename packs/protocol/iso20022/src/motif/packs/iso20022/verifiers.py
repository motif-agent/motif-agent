"""A verifier that recomputes the group header totals of a released pain.001 or pacs.008."""

from collections.abc import Sequence
from typing import Any

from motif.agent.packkit import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult
from motif.packs.iso20022 import totals


def _located(released: Any, field: str | None) -> tuple[Any, bool]:
    value = released
    for key in () if field is None else field.split("."):
        if not isinstance(value, dict) or key not in value:
            return None, False
        value = value[key]
    return value, True


class TotalsVerifier:
    """The released value (or its dotted ``field``) is the message XML as text."""

    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str | None = None,
        verifier_id: str = "payment-totals",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        target = self._field or ""
        message, found = _located(subject.value, self._field)
        if not found:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic("field_missing", target),))
        if not isinstance(message, str):
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("field_invalid", target, "must be XML text"),)
            )
        try:
            found_totals = totals.reconcile(message)
        except ValueError as error:
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("field_invalid", target, str(error)),)
            )
        if not found_totals:
            return VerificationResult(Verdict.PASS)
        return VerificationResult(
            Verdict.FAIL,
            tuple(
                Diagnostic(
                    item.code,
                    item.target,
                    f"declares {item.declared}, the transactions give {item.actual}",
                )
                for item in found_totals
            ),
        )


__all__ = ["TotalsVerifier"]
