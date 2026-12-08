"""Verifiers that recompute released loan figures; ``field`` is a dotted path to them."""

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult
from motif.packs.finance._common import MAX_TEXT, MONTHS_PER_YEAR, PRECISION, bounded, rounded
from motif.packs.finance.loan import interest, schedule

MODULE = "packs/finance/loan/verifiers.py"
ROW_FIELDS = ("period", "payment", "interest", "principal", "balance")


@dataclass(frozen=True)
class _Row:
    period: int
    payment: Decimal
    interest: Decimal
    principal: Decimal
    balance: Decimal


DEFAULT_PLACES = 2


class _Unreadable(Exception):
    def __init__(self, diagnostic: Diagnostic, verdict: Verdict) -> None:
        super().__init__(diagnostic.code)
        self.diagnostic = diagnostic
        self.verdict = verdict


def _missing(target: str) -> _Unreadable:
    return _Unreadable(Diagnostic("field_missing", target), Verdict.UNKNOWN)


def _invalid(target: str, detail: str) -> _Unreadable:
    return _Unreadable(Diagnostic("field_invalid", target, detail), Verdict.FAIL)


def _located(released: Any, field: str | None) -> Any:
    if field is None:
        return released
    value = released
    for key in field.split("."):
        if not isinstance(value, dict) or key not in value:
            raise _missing(field)
        value = value[key]
    return value


def _entry(value: Any, key: str, target: str) -> Any:
    if not isinstance(value, dict):
        raise _invalid(target.rpartition(".")[0], "must be an object")
    if key not in value:
        raise _missing(target)
    return value[key]


def _number(value: Any, target: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise _invalid(target, "must be a number or decimal text")
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise _invalid(target, f"must be at most {MAX_TEXT} characters")
    try:
        return bounded(MODULE, target, Decimal(str(value)))
    except InvalidOperation:
        raise _invalid(target, f"{value!r} is not a decimal number") from None
    except ValueError as error:
        raise _invalid(target, str(error)) from None


def _whole(value: Any, target: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid(target, "must be an integer")
    return value


def _within(path: str, field: str | None) -> str:
    return path if field is None else f"{field}.{path}"


def _result(diagnostics: Sequence[Diagnostic]) -> VerificationResult:
    if not diagnostics:
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, tuple(diagnostics))


class RepaymentVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str | None = None,
        verifier_id: str = "repayment-schedule",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        try:
            plan = _located(json.loads(subject.content), self._field)
            return _result(list(self._problems(plan)))
        except _Unreadable as unreadable:
            return VerificationResult(unreadable.verdict, (unreadable.diagnostic,))

    def _problems(self, plan: Any) -> Iterator[Diagnostic]:
        at = self._target
        method = _entry(plan, "method", at("method"))
        if method not in schedule.METHODS:
            raise _invalid(at("method"), f"must be one of {list(schedule.METHODS)}")
        loan = _number(_entry(plan, "principal", at("principal")), at("principal"))
        yearly = _number(_entry(plan, "annual_rate", at("annual_rate")), at("annual_rate"))
        months = _whole(_entry(plan, "months", at("months")), at("months"))
        places = _whole(_entry(plan, "places", at("places")), at("places"))
        rows = _entry(plan, "rows", at("rows"))
        if not isinstance(rows, list):
            raise _invalid(at("rows"), "must be a list")
        try:
            expected = schedule.generate(loan, yearly, months, method=method, places=places)
        except ValueError as error:
            raise _invalid(at("rows"), str(error)) from None
        read = [self._row(row, index) for index, row in enumerate(rows)]
        if len(read) != months:
            yield Diagnostic("schedule_mismatch", at("rows"), f"{len(read)} rows for {months}")
        balance = loan
        with localcontext(prec=PRECISION):
            for index, current in enumerate(read):
                yield from self._row_problems(index, current, balance, yearly=yearly, places=places)
                last = index >= min(len(read), months) - 1
                if not last and current.principal != expected.rows[index].principal:
                    yield Diagnostic(
                        "method_mismatch",
                        at(f"rows.{index}.principal"),
                        f"{method} repays {expected.rows[index].principal}, "
                        f"not {current.principal}",
                    )
                balance = current.balance
        if balance != 0:
            yield Diagnostic("balance_unpaid", at("rows"), f"{balance} is left")
        repaid = sum((row.principal for row in read), Decimal(0))
        if repaid != loan:
            yield Diagnostic("principal_mismatch", at("rows"), f"{repaid} repaid of {loan}")

    def _row_problems(
        self, index: int, current: _Row, balance: Decimal, *, yearly: Decimal, places: int
    ) -> Iterator[Diagnostic]:
        at = self._target
        row = f"rows.{index}"
        if current.period != index + 1:
            yield Diagnostic("schedule_mismatch", at(f"{row}.period"), f"expected {index + 1}")
        try:
            owed = rounded(balance * yearly / MONTHS_PER_YEAR, places)
        except ValueError as error:
            raise _invalid(at(f"{row}.interest"), str(error)) from None
        if current.interest != owed:
            yield Diagnostic("interest_mismatch", at(f"{row}.interest"), f"expected {owed}")
        paid = current.interest + current.principal
        if current.payment != paid:
            yield Diagnostic("payment_mismatch", at(f"{row}.payment"), f"expected {paid}")
        remaining = balance - current.principal
        if current.balance != remaining:
            yield Diagnostic("balance_mismatch", at(f"{row}.balance"), f"expected {remaining}")

    def _row(self, row: Any, index: int) -> _Row:
        target = self._target(f"rows.{index}")
        values = [_entry(row, key, f"{target}.{key}") for key in ROW_FIELDS]
        period = _whole(values[0], f"{target}.period")
        payment, charged, part, left = (
            _number(value, f"{target}.{key}")
            for key, value in zip(ROW_FIELDS[1:], values[1:], strict=True)
        )
        return _Row(period, payment, charged, part, left)

    def _target(self, path: str) -> str:
        return _within(path, self._field)


class InterestVerifier:
    """``places`` defaults to 2; ``days`` and ``basis`` are compared when released."""

    verifier_version = "2"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str | None = None,
        verifier_id: str = "interest-amount",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        try:
            released = _located(json.loads(subject.content), self._field)
            return _result(list(self._problems(released)))
        except _Unreadable as unreadable:
            return VerificationResult(unreadable.verdict, (unreadable.diagnostic,))

    def _problems(self, released: Any) -> Iterator[Diagnostic]:
        at = self._target
        given = {
            key: _entry(released, key, at(key))
            for key in ("principal", "rate", "start", "end", "convention", "amount")
        }
        amount = _number(given["amount"], at("amount"))
        for key in ("start", "end", "convention"):
            if not isinstance(given[key], str):
                raise _invalid(at(key), "must be text")
        places = _whole(released.get("places", DEFAULT_PLACES), at("places"))
        try:
            expected = interest.calculate(
                _number(given["principal"], at("principal")),
                _number(given["rate"], at("rate")),
                given["start"],
                given["end"],
                convention=given["convention"],
                places=places,
            )
        except ValueError as error:
            raise _invalid(self._field or "", str(error)) from None
        for key, value in (("days", expected.days), ("basis", expected.basis)):
            if key in released and _whole(released[key], at(key)) != value:
                yield Diagnostic(f"{key}_mismatch", at(key), f"expected {value}")
        if amount != expected.amount:
            yield Diagnostic("interest_mismatch", at("amount"), f"expected {expected.amount}")

    def _target(self, path: str) -> str:
        return _within(path, self._field)


__all__ = ["InterestVerifier", "RepaymentVerifier"]
