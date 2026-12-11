"""A verifier that recomputes released currency transaction totals; ``field`` is a dotted path."""

from collections.abc import Iterator, Sequence
from typing import Any

from motif.agent.packkit import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult
from motif.packs.antimoneylaundering import currency
from motif.packs.antimoneylaundering._checks import require_money

MODULE = "packs/antimoneylaundering/verifiers.py"
FIELDS = ("transactions", "totals", "report", "applied")
KEYS = ("customer", "day", "direction")


class _Unreadable(Exception):
    def __init__(self, diagnostic: Diagnostic, verdict: Verdict) -> None:
        super().__init__(diagnostic.code)
        self.diagnostic = diagnostic
        self.verdict = verdict


class CurrencyVerifier:
    """Recomputes the daily totals, report flags and due dates from the released transactions."""

    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str | None = None,
        verifier_id: str = "currency-report",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        try:
            found = list(self._problems(self._located(subject.value)))
        except _Unreadable as unreadable:
            return VerificationResult(unreadable.verdict, (unreadable.diagnostic,))
        if not found:
            return VerificationResult(Verdict.PASS)
        return VerificationResult(Verdict.FAIL, tuple(found))

    def _located(self, released: Any) -> Any:
        value = released
        for key in [] if self._field is None else self._field.split("."):
            if not isinstance(value, dict) or key not in value:
                raise self._missing("")
            value = value[key]
        return value

    def _problems(self, released: Any) -> Iterator[Diagnostic]:
        at = self._target
        values = [self._entry(released, key, key) for key in FIELDS]
        transactions, totals, report, applied = values
        if not isinstance(totals, list):
            raise self._invalid("totals", "must be a list")
        if not isinstance(report, bool):
            raise self._invalid("report", "must be true or false")
        try:
            expected = currency.evaluate(transactions)
        except ValueError as error:
            raise self._invalid("transactions", str(error)) from None
        if len(totals) != len(expected.totals):
            yield Diagnostic("totals_mismatch", at("totals"), f"expected {len(expected.totals)}")
        for index, (given, total) in enumerate(zip(totals, expected.totals, strict=False)):
            yield from self._total_problems(f"totals.{index}", given, total)
        if report != expected.report:
            yield Diagnostic("report_mismatch", at("report"), f"expected {expected.report}")
        if applied != list(expected.applied):
            yield Diagnostic(
                "applied_mismatch", at("applied"), f"expected {list(expected.applied)}"
            )

    def _total_problems(self, path: str, given: Any, total: currency.Total) -> Iterator[Diagnostic]:
        at = self._target
        keys = [self._entry(given, key, f"{path}.{key}") for key in KEYS]
        if keys != [total.customer, total.day.isoformat(), total.direction.value]:
            yield Diagnostic("totals_mismatch", at(path), f"expected {total.customer} {total.day}")
            return
        given_amount = self._entry(given, "amount", f"{path}.amount")
        reported = self._entry(given, "report", f"{path}.report")
        try:
            amount = require_money(MODULE, at(f"{path}.amount"), given_amount)
        except ValueError as error:
            raise self._invalid(f"{path}.amount", str(error)) from None
        if amount != total.amount:
            yield Diagnostic("amount_mismatch", at(f"{path}.amount"), f"expected {total.amount}")
        if reported != total.report:
            yield Diagnostic("report_mismatch", at(f"{path}.report"), f"expected {total.report}")
        due = None if total.due is None else total.due.isoformat()
        if self._entry(given, "due", f"{path}.due") != due:
            yield Diagnostic("due_mismatch", at(f"{path}.due"), f"expected {due}")

    def _entry(self, value: Any, key: str, path: str) -> Any:
        if not isinstance(value, dict):
            raise self._invalid(path.rpartition(".")[0], "must be an object")
        if key not in value:
            raise self._missing(path)
        return value[key]

    def _missing(self, path: str) -> _Unreadable:
        return _Unreadable(Diagnostic("field_missing", self._target(path)), Verdict.UNKNOWN)

    def _invalid(self, path: str, detail: str) -> _Unreadable:
        return _Unreadable(Diagnostic("field_invalid", self._target(path), detail), Verdict.FAIL)

    def _target(self, path: str) -> str:
        if self._field is None:
            return path
        return f"{self._field}.{path}" if path else self._field


__all__ = ["CurrencyVerifier"]
