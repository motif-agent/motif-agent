"""Verifiers that recompute released loan figures instead of trusting them.

``RepaymentVerifier`` checks a released schedule, in the shape of ``Schedule.to_dict``: each
month's interest is the balance before it times ``annual_rate / 12``, rounded to ``places``
with ROUND_HALF_UP; each payment is its interest plus its principal part; each balance is the
one before less the principal part; the balance ends at 0; the principal parts add up to the
loan; and the parts follow the method (equal payments, equal principal or principal at the
end). ``InterestVerifier`` recomputes an amount released in the shape of ``Interest.to_dict``.

Give ``field`` (a dotted path such as ``loan.schedule``) when the figures are inside a larger
released value. A missing field gives ``UNKNOWN`` with ``field_missing``; a value that cannot be
read gives ``FAIL`` with ``field_invalid``; figures that do not add up give ``FAIL`` with
``schedule_mismatch``, ``interest_mismatch``, ``payment_mismatch``, ``balance_mismatch``,
``balance_unpaid``, ``principal_mismatch``, ``method_mismatch`` or ``days_mismatch``.
"""

import json
from collections.abc import Iterator, Sequence
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult
from motif.packs.finance import interest, schedule
from motif.packs.finance._checks import PRECISION, rounded

ROW_FIELDS = ("period", "payment", "interest", "principal", "balance")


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
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise _invalid(target, f"{value!r} is not a decimal number") from None
    if not number.is_finite():
        raise _invalid(target, "must be finite")
    return number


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
    """Passes a released loan schedule only when its figures add up."""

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
            for index, (period, payment, charged, part, left) in enumerate(read):
                row = f"rows.{index}"
                yield from self._row_problems(
                    row, index, period, payment, charged, part, left, balance, yearly, places
                )
                if index < min(len(read), months) - 1 and part != expected.rows[index].principal:
                    yield Diagnostic(
                        "method_mismatch",
                        at(f"{row}.principal"),
                        f"{method} repays {expected.rows[index].principal}, not {part}",
                    )
                balance = left
        if balance != 0:
            yield Diagnostic("balance_unpaid", at("rows"), f"{balance} is left")
        repaid = sum((row[3] for row in read), Decimal(0))
        if repaid != loan:
            yield Diagnostic("principal_mismatch", at("rows"), f"{repaid} repaid of {loan}")

    def _row_problems(
        self,
        row: str,
        index: int,
        period: int,
        payment: Decimal,
        charged: Decimal,
        part: Decimal,
        left: Decimal,
        balance: Decimal,
        yearly: Decimal,
        places: int,
    ) -> Iterator[Diagnostic]:
        at = self._target
        if period != index + 1:
            yield Diagnostic("schedule_mismatch", at(f"{row}.period"), f"expected {index + 1}")
        owed = rounded(balance * yearly / 12, places)
        if charged != owed:
            yield Diagnostic("interest_mismatch", at(f"{row}.interest"), f"expected {owed}")
        if payment != charged + part:
            yield Diagnostic("payment_mismatch", at(f"{row}.payment"), f"expected {charged + part}")
        if left != balance - part:
            yield Diagnostic("balance_mismatch", at(f"{row}.balance"), f"expected {balance - part}")

    def _row(self, row: Any, index: int) -> tuple[int, Decimal, Decimal, Decimal, Decimal]:
        target = self._target(f"rows.{index}")
        values = [_entry(row, key, f"{target}.{key}") for key in ROW_FIELDS]
        period = _whole(values[0], f"{target}.period")
        payment, charged, part, left = (
            _number(value, f"{target}.{key}")
            for key, value in zip(ROW_FIELDS[1:], values[1:], strict=True)
        )
        return period, payment, charged, part, left

    def _target(self, path: str) -> str:
        return _within(path, self._field)


class InterestVerifier:
    """Passes a released interest amount only when recomputing it gives the same figure."""

    verifier_version = "1"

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
        # Without ``places``, the amount's own decimals say how it was rounded.
        places = released.get("places", max(0, -int(amount.as_tuple().exponent)))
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
        if "days" in released and released["days"] != expected.days:
            yield Diagnostic("days_mismatch", at("days"), f"expected {expected.days}")
        if amount != expected.amount:
            yield Diagnostic("interest_mismatch", at("amount"), f"expected {expected.amount}")

    def _target(self, path: str) -> str:
        return _within(path, self._field)


__all__ = ["InterestVerifier", "RepaymentVerifier"]
