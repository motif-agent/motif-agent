from datetime import date, datetime
from decimal import Decimal

import pytest

from tystio.agent.contracts import Money
from tystio.packs.iso20022 import totals
from tystio.packs.iso20022.message import statement
from tystio.packs.iso20022.message.party import Account, Remittance
from tystio.packs.iso20022.message.statement import Direction

CURRENT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
 <BkToCstmrStmt>
  <GrpHdr><MsgId>STMT-2026-12-10</MsgId><CreDtTm>2026-12-10T18:00:00</CreDtTm></GrpHdr>
  <Stmt>
   <Id>S-342</Id>
   <ElctrncSeqNb>342</ElctrncSeqNb>
   <CreDtTm>2026-12-10T18:00:00</CreDtTm>
   <FrToDt><FrDtTm>2026-12-10T00:00:00</FrDtTm><ToDtTm>2026-12-10T23:59:59</ToDtTm></FrToDt>
   <Acct><Id><IBAN>DE89370400440532013000</IBAN></Id><Ccy>EUR</Ccy></Acct>
   <Bal>
    <Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp>
    <Amt Ccy="EUR">1000.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2026-12-10</Dt></Dt>
   </Bal>
   <Bal>
    <Tp><CdOrPrtry><Prtry>INTRADAY</Prtry></CdOrPrtry></Tp>
    <Amt Ccy="EUR">0</Amt><CdtDbtInd>DBIT</CdtDbtInd><Dt><DtTm>2026-12-10T12:00:00</DtTm></Dt>
   </Bal>
   <Ntry>
    <NtryRef>1</NtryRef>
    <Amt Ccy="EUR">250.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><RvslInd>false</RvslInd>
    <Sts><Cd>BOOK</Cd></Sts>
    <BookgDt><Dt>2026-12-10</Dt></BookgDt><ValDt><Dt>2026-12-11</Dt></ValDt>
    <AcctSvcrRef>BANK-REF-1</AcctSvcrRef>
    <NtryDtls><TxDtls>
     <Refs><EndToEndId>E2E-INVOICE-1</EndToEndId></Refs>
     <Amt Ccy="EUR">250.00</Amt>
     <RltdPties>
      <Cdtr><Pty><Nm>Example Ltd</Nm></Pty></Cdtr>
      <CdtrAcct><Id><IBAN>GB82WEST12345698765432</IBAN></Id></CdtrAcct>
     </RltdPties>
     <RmtInf><Ustrd>Invoice 2026-001</Ustrd></RmtInf>
    </TxDtls></NtryDtls>
   </Ntry>
   <Ntry>
    <Amt Ccy="EUR">80.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><RvslInd>1</RvslInd>
    <Sts><Prtry>HELD</Prtry></Sts>
    <NtryDtls><TxDtls><Refs><EndToEndId>NOTPROVIDED</EndToEndId></Refs></TxDtls></NtryDtls>
   </Ntry>
  </Stmt>
 </BkToCstmrStmt>
</Document>"""

LEGACY = """<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02">
 <BkToCstmrStmt>
  <GrpHdr><MsgId>OLD</MsgId><CreDtTm>2026-12-09T18:00:00</CreDtTm></GrpHdr>
  <Stmt><Id>S-1</Id><Acct><Id><Othr><Id>0532013000</Id></Othr></Id></Acct>
   <Ntry><Amt Ccy="EUR">80.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts>BOOK</Sts>
    <BookgDt><Dt>2026-12-09</Dt></BookgDt>
    <NtryDtls><TxDtls><RltdPties><Dbtr><Nm>Kim</Nm></Dbtr>
     <DbtrAcct><Id><IBAN>NL91ABNA0417164300</IBAN></Id></DbtrAcct></RltdPties></TxDtls></NtryDtls>
   </Ntry>
  </Stmt>
 </BkToCstmrStmt>
</Document>"""


def test_a_statement_is_read_with_balances_and_entries() -> None:
    message = statement.parse(CURRENT)
    (account,) = message.statements
    assert (message.version, message.message_id) == ("camt.053.001.08", "STMT-2026-12-10")
    assert message.created == datetime(2026, 12, 10, 18)
    assert (account.statement_id, account.sequence) == ("S-342", 342)
    assert (account.created, account.start, account.end) == (
        datetime(2026, 12, 10, 18),
        datetime(2026, 12, 10),
        datetime(2026, 12, 10, 23, 59, 59),
    )
    assert account.account == Account(iban="DE89370400440532013000", currency="EUR")
    opening, intraday = account.balances
    assert (opening.kind, opening.amount, opening.direction, opening.day) == (
        "OPBD",
        Money(Decimal("1000.00"), "EUR"),
        Direction.CREDIT,
        date(2026, 12, 10),
    )
    assert (intraday.kind, intraday.day, str(intraday.signed)) == (
        "INTRADAY",
        datetime(2026, 12, 10, 12),
        "0",
    )
    debit, credit = account.entries
    assert (debit.reference, debit.status, debit.reversal) == ("1", "BOOK", False)
    assert debit.direction is intraday.direction is Direction.DEBIT
    assert (debit.booking, debit.value) == (date(2026, 12, 10), date(2026, 12, 11))
    assert (debit.servicer_reference, debit.signed) == ("BANK-REF-1", Decimal("-250.00"))
    (detail,) = debit.details
    assert (detail.end_to_end, detail.amount) == ("E2E-INVOICE-1", Money(Decimal("250.00"), "EUR"))
    assert (detail.debtor, detail.creditor) == (None, "Example Ltd")
    assert (detail.debtor_account, detail.creditor_account) == (
        None,
        Account(iban="GB82WEST12345698765432"),
    )
    assert detail.remittance == Remittance(unstructured=("Invoice 2026-001",))
    assert (credit.status, credit.reversal, credit.signed) == ("HELD", True, Decimal("80.00"))
    assert (credit.booking, credit.reference) == (None, None)
    assert credit.details[0].creditor is None


def test_an_older_statement_with_plain_codes_and_parties_is_read() -> None:
    message = statement.parse(LEGACY)
    account = message.statements[0]
    (entry,) = account.entries
    assert account.account == Account(other="0532013000")
    assert (account.sequence, account.start, account.balances) == (None, None, ())
    assert (entry.status, entry.reversal) == ("BOOK", False)
    (detail,) = entry.details
    assert (detail.debtor, detail.end_to_end) == ("Kim", None)
    assert detail.debtor_account == Account(iban="NL91ABNA0417164300")


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("<CdtDbtInd>CRDT</CdtDbtInd><Dt>", "<CdtDbtInd>CR</CdtDbtInd><Dt>", "'CR' must be CRDT"),
        ("<RvslInd>1</RvslInd>", "<RvslInd>yes</RvslInd>", "'yes' must be true or false"),
    ],
)
def test_unknown_indicators_are_refused(old: str, new: str, error: str) -> None:
    with pytest.raises(ValueError, match="^packs/iso20022/message/statement.py: .*" + error):
        statement.parse(CURRENT.replace(old, new, 1))


def test_a_statement_message_without_statements_is_refused() -> None:
    start, end = CURRENT.index("<Stmt>"), CURRENT.index("</Stmt>") + len("</Stmt>")
    with pytest.raises(ValueError, match="statement.py: BkToCstmrStmt/Stmt: missing"):
        statement.parse(CURRENT[:start] + CURRENT[end:])


def test_a_statement_has_no_totals_to_reconcile() -> None:
    with pytest.raises(ValueError, match="totals.py: message: camt.053 has no totals"):
        totals.reconcile(CURRENT)
