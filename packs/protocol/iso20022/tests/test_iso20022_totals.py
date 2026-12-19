from datetime import datetime
from decimal import Decimal

import pytest

from tystio.agent.contracts import Money
from tystio.agent.sdk import Diagnostic, Verdict, VerificationResult
from tystio.agent.sdk.testing import verified
from tystio.packs.iso20022 import TotalsVerifier, totals
from tystio.packs.iso20022.message import initiation
from tystio.packs.iso20022.message.party import Account, Agent, Party
from tystio.packs.iso20022.totals import Discrepancy


def batch(
    *amounts: str, count: int | None = None, total: str | None = None
) -> initiation.PaymentBatch:
    return initiation.PaymentBatch(
        payment_id="P",
        execution=datetime(2026, 12, 11).date(),
        debtor=Party(name="Example GmbH"),
        debtor_account=Account(iban="DE89370400440532013000"),
        debtor_agent=Agent(bic="COBADEFFXXX"),
        transfers=tuple(
            initiation.CreditTransfer(
                f"E2E-{index}",
                Money(Decimal(value), "EUR" if index else "USD"),
                Party(name="Example Ltd"),
                Account(iban="GB82WEST12345698765432"),
            )
            for index, value in enumerate(amounts)
        ),
        count=count,
        control_sum=None if total is None else Decimal(total),
    )


def message(
    *batches: initiation.PaymentBatch, count: int, total: str | None
) -> initiation.Initiation:
    header = initiation.GroupHeader(
        "M",
        datetime(2026, 12, 10, 9),
        count,
        Party(name="Example GmbH"),
        None if total is None else Decimal(total),
    )
    return initiation.Initiation("pain.001.001.09", header, batches)


def test_matching_totals_reconcile_to_nothing_whatever_the_currencies() -> None:
    consistent = message(batch("10.00", "5.5", count=2, total="15.50"), count=2, total="15.5")
    assert totals.reconcile(consistent) == ()
    assert totals.reconcile(initiation.encode(consistent)) == ()


def test_every_disagreeing_count_and_sum_is_reported_with_its_path() -> None:
    found = totals.reconcile(
        message(
            batch("10.00", count=2, total="10.00"),
            batch("1.00", "2.00", count=2, total="4.00"),
            count=4,
            total="13.00",
        )
    )
    assert found == (
        Discrepancy("count_mismatch", "GrpHdr/NbOfTxs", Decimal(4), Decimal(3)),
        Discrepancy("count_mismatch", "PmtInf[0]/NbOfTxs", Decimal(2), Decimal(1)),
        Discrepancy("sum_mismatch", "PmtInf[1]/CtrlSum", Decimal("4.00"), Decimal("3.00")),
    )


def test_the_verifier_declares_itself() -> None:
    verifier = TotalsVerifier("payment.totals")
    assert (verifier.dimension_id, verifier.verifier_id, verifier.verifier_version) == (
        "payment.totals",
        "payment-totals",
        "1",
    )


async def test_a_released_message_with_matching_totals_passes() -> None:
    xml = initiation.encode(message(batch("10.00", count=1), count=1, total="10.00")).decode()
    result = await verified(TotalsVerifier("payment", field="file.xml"), {"file": {"xml": xml}})
    assert result == VerificationResult(Verdict.PASS)


async def test_a_released_message_with_a_wrong_control_sum_fails() -> None:
    good = initiation.encode(message(batch("10.00"), count=1, total="10.00")).decode()
    wrong = good.replace("<CtrlSum>10.00</CtrlSum>", "<CtrlSum>11.00</CtrlSum>")
    result = await verified(TotalsVerifier("payment"), wrong)
    assert result == VerificationResult(
        Verdict.FAIL,
        (
            Diagnostic(
                "sum_mismatch",
                "GrpHdr/CtrlSum",
                "declares 11.00, the transactions give 10.00",
            ),
        ),
    )


@pytest.mark.parametrize(
    ("subject", "field", "verdict", "diagnostic"),
    [
        ({"other": 1}, "file.xml", Verdict.UNKNOWN, Diagnostic("field_missing", "file.xml")),
        ({"file": "x"}, "file.xml", Verdict.UNKNOWN, Diagnostic("field_missing", "file.xml")),
        ({"xml": 1}, "xml", Verdict.FAIL, Diagnostic("field_invalid", "xml", "must be XML text")),
        (
            "<Document/>",
            None,
            Verdict.FAIL,
            Diagnostic(
                "field_invalid",
                "",
                "packs/iso20022/message/kind.py: data: '' is not an ISO 20022 message namespace",
            ),
        ),
    ],
)
async def test_missing_or_unreadable_messages_are_not_passed(
    subject: object, field: str | None, verdict: Verdict, diagnostic: Diagnostic
) -> None:
    result = await verified(TotalsVerifier("payment", field=field), subject)
    assert result == VerificationResult(verdict, (diagnostic,))
