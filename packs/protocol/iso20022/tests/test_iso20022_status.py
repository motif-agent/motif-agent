from datetime import datetime
from decimal import Decimal

from tystio.agent.contracts import Money
from tystio.packs.iso20022.message import status
from tystio.packs.iso20022.message.status import Reason

REPORT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.002.001.10">
 <CstmrPmtStsRpt>
  <GrpHdr><MsgId>STS-1</MsgId><CreDtTm>2026-12-10T11:00:00</CreDtTm></GrpHdr>
  <OrgnlGrpInfAndSts>
   <OrgnlMsgId>MSG-2026-12-10-001</OrgnlMsgId>
   <OrgnlMsgNmId>pain.001.001.09</OrgnlMsgNmId>
   <OrgnlNbOfTxs>2</OrgnlNbOfTxs>
   <OrgnlCtrlSum>1500.50</OrgnlCtrlSum>
   <GrpSts>PART</GrpSts>
  </OrgnlGrpInfAndSts>
  <OrgnlPmtInfAndSts>
   <OrgnlPmtInfId>PMT-001</OrgnlPmtInfId>
   <PmtInfSts>PART</PmtInfSts>
   <TxInfAndSts>
    <StsId>1</StsId>
    <OrgnlInstrId>INSTR-1</OrgnlInstrId>
    <OrgnlEndToEndId>E2E-INVOICE-1</OrgnlEndToEndId>
    <TxSts>ACSC</TxSts>
   </TxInfAndSts>
   <TxInfAndSts>
    <OrgnlEndToEndId>E2E-INVOICE-2</OrgnlEndToEndId>
    <TxSts>RJCT</TxSts>
    <StsRsnInf>
     <Rsn><Cd>AC01</Cd></Rsn>
     <AddtlInf>Account identifier incorrect</AddtlInf>
     <AddtlInf>Check the IBAN</AddtlInf>
    </StsRsnInf>
    <OrgnlTxRef><Amt><InstdAmt Ccy="EUR">500.50</InstdAmt></Amt></OrgnlTxRef>
   </TxInfAndSts>
  </OrgnlPmtInfAndSts>
 </CstmrPmtStsRpt>
</Document>"""

REJECTED = """<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.002.001.03">
 <CstmrPmtStsRpt>
  <GrpHdr><MsgId>STS-2</MsgId><CreDtTm>2026-12-10T11:00:00</CreDtTm></GrpHdr>
  <OrgnlGrpInfAndSts><OrgnlMsgId>M3</OrgnlMsgId><OrgnlMsgNmId>pain.001.001.03</OrgnlMsgNmId>
   <GrpSts>RJCT</GrpSts><StsRsnInf><Rsn><Prtry>DUPL-FILE</Prtry></Rsn></StsRsnInf>
  </OrgnlGrpInfAndSts>
 </CstmrPmtStsRpt>
</Document>"""


def test_a_status_report_is_read_per_group_payment_and_transaction() -> None:
    report = status.parse(REPORT)
    assert (report.version, report.message_id) == ("pain.002.001.10", "STS-1")
    assert report.created == datetime(2026, 12, 10, 11)
    assert (report.original_message_id, report.original_kind) == (
        "MSG-2026-12-10-001",
        "pain.001.001.09",
    )
    assert (report.original_count, report.original_sum) == (2, Decimal("1500.50"))
    assert (report.status, report.reasons) == ("PART", ())
    (payment,) = report.payments
    assert (payment.payment_id, payment.status, payment.reasons) == ("PMT-001", "PART", ())
    accepted, rejected = payment.transactions
    assert (accepted.instruction_id, accepted.end_to_end, accepted.status) == (
        "INSTR-1",
        "E2E-INVOICE-1",
        "ACSC",
    )
    assert (accepted.reasons, accepted.amount) == ((), None)
    assert rejected.status == "RJCT"
    assert rejected.amount == Money(Decimal("500.50"), "EUR")
    (reason,) = rejected.reasons
    assert (reason.code, reason.proprietary, reason.information) == (
        "AC01",
        None,
        ("Account identifier incorrect", "Check the IBAN"),
    )


def test_a_whole_file_rejection_has_a_group_reason_and_no_payments() -> None:
    report = status.parse(REJECTED)
    assert (report.version, report.status, report.payments) == ("pain.002.001.03", "RJCT", ())
    assert report.reasons == (Reason(proprietary="DUPL-FILE"),)
    assert (report.original_count, report.original_sum) == (None, None)
