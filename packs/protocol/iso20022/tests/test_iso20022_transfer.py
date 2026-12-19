from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from tystio.agent.contracts import Money
from tystio.packs.iso20022 import totals
from tystio.packs.iso20022.message import transfer
from tystio.packs.iso20022.message.party import Account, Agent, Party, Remittance

INTERBANK = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
 <FIToFICstmrCdtTrf>
  <GrpHdr>
   <MsgId>PACS-1</MsgId>
   <CreDtTm>2026-12-10T10:15:30.250Z</CreDtTm>
   <NbOfTxs>2</NbOfTxs>
   <CtrlSum>350.75</CtrlSum>
   <TtlIntrBkSttlmAmt Ccy="EUR">350.75</TtlIntrBkSttlmAmt>
   <IntrBkSttlmDt>2026-12-10</IntrBkSttlmDt>
   <SttlmInf><SttlmMtd>CLRG</SttlmMtd></SttlmInf>
  </GrpHdr>
  <CdtTrfTxInf>
   <PmtId>
    <InstrId>I-1</InstrId><EndToEndId>E2E-1</EndToEndId><TxId>TX-1</TxId>
    <UETR>8a562c67-ca16-48ba-b074-65581be6f001</UETR>
   </PmtId>
   <IntrBkSttlmAmt Ccy="EUR">300.00</IntrBkSttlmAmt>
   <IntrBkSttlmDt>2026-12-10</IntrBkSttlmDt>
   <InstdAmt Ccy="EUR">300.00</InstdAmt>
   <ChrgBr>SLEV</ChrgBr>
   <Dbtr><Nm>Example GmbH</Nm></Dbtr>
   <DbtrAcct><Id><IBAN>DE89370400440532013000</IBAN></Id></DbtrAcct>
   <DbtrAgt><FinInstnId><BICFI>COBADEFFXXX</BICFI></FinInstnId></DbtrAgt>
   <CdtrAgt><FinInstnId><BICFI>ABNANL2A</BICFI></FinInstnId></CdtrAgt>
   <Cdtr><Nm>Voorbeeld BV</Nm></Cdtr>
   <CdtrAcct><Id><IBAN>NL91ABNA0417164300</IBAN></Id></CdtrAcct>
   <RmtInf><Ustrd>Order 77</Ustrd></RmtInf>
  </CdtTrfTxInf>
  <CdtTrfTxInf>
   <PmtId><EndToEndId>E2E-2</EndToEndId></PmtId>
   <IntrBkSttlmAmt Ccy="EUR">50.75</IntrBkSttlmAmt>
   <Dbtr><Nm>Example GmbH</Nm></Dbtr>
   <DbtrAgt><FinInstnId><BICFI>COBADEFFXXX</BICFI></FinInstnId></DbtrAgt>
   <CdtrAgt><FinInstnId><BICFI>ABNANL2A</BICFI></FinInstnId></CdtrAgt>
   <Cdtr><Nm>Ander BV</Nm></Cdtr>
  </CdtTrfTxInf>
 </FIToFICstmrCdtTrf>
</Document>"""


def test_an_interbank_transfer_is_read_into_typed_values() -> None:
    message = transfer.parse(INTERBANK)
    header = message.header
    assert message.version == "pacs.008.001.08"
    assert (header.message_id, header.count, header.method) == ("PACS-1", 2, "CLRG")
    assert header.created == datetime(2026, 12, 10, 10, 15, 30, 250000, tzinfo=UTC)
    assert header.control_sum == Decimal("350.75")
    assert header.total == Money(Decimal("350.75"), "EUR")
    assert header.settlement == date(2026, 12, 10)
    first, second = message.transfers
    assert (first.instruction_id, first.end_to_end, first.transaction_id) == (
        "I-1",
        "E2E-1",
        "TX-1",
    )
    assert first.uetr == "8a562c67-ca16-48ba-b074-65581be6f001"
    assert first.amount == first.instructed == Money(Decimal("300.00"), "EUR")
    assert (first.settlement, first.charges) == (date(2026, 12, 10), "SLEV")
    assert first.debtor == Party(name="Example GmbH")
    assert first.debtor_account == Account(iban="DE89370400440532013000")
    assert (first.debtor_agent, first.creditor_agent) == (
        Agent(bic="COBADEFFXXX"),
        Agent(bic="ABNANL2A"),
    )
    assert first.creditor == Party(name="Voorbeeld BV")
    assert first.creditor_account == Account(iban="NL91ABNA0417164300")
    assert first.remittance == Remittance(unstructured=("Order 77",))
    assert (second.debtor_account, second.instructed, second.uetr) == (None, None, None)
    assert message.discrepancies == ()


@pytest.mark.parametrize(
    ("old", "new", "code", "declared", "actual"),
    [
        ("<NbOfTxs>2</NbOfTxs>", "<NbOfTxs>3</NbOfTxs>", "count_mismatch", "3", "2"),
        (
            "<CtrlSum>350.75</CtrlSum>",
            "<CtrlSum>350.70</CtrlSum>",
            "sum_mismatch",
            "350.70",
            "350.75",
        ),
        ('"EUR">350.75</Ttl', '"EUR">351</Ttl', "total_mismatch", "351", "350.75"),
        ('"EUR">350.75</Ttl', '"USD">350.75</Ttl', "total_mismatch", "350.75", "350.75"),
    ],
)
def test_header_totals_that_disagree_are_reported(
    old: str, new: str, code: str, declared: str, actual: str
) -> None:
    (found,) = totals.reconcile(INTERBANK.replace(old, new, 1))
    assert (found.code, found.declared, found.actual) == (code, Decimal(declared), Decimal(actual))


def test_a_header_without_totals_has_nothing_to_reconcile() -> None:
    bare = INTERBANK.replace('<TtlIntrBkSttlmAmt Ccy="EUR">350.75</TtlIntrBkSttlmAmt>', "")
    message = transfer.parse(bare.replace("<CtrlSum>350.75</CtrlSum>", ""))
    assert (message.header.total, message.header.control_sum) == (None, None)
    assert totals.reconcile(message) == ()


def test_a_transfer_message_without_transactions_is_refused() -> None:
    start = INTERBANK.index("<CdtTrfTxInf>")
    end = INTERBANK.rindex("</CdtTrfTxInf>") + len("</CdtTrfTxInf>")
    with pytest.raises(ValueError, match="transfer.py: FIToFICstmrCdtTrf/CdtTrfTxInf: missing"):
        transfer.parse(INTERBANK[:start] + INTERBANK[end:])
