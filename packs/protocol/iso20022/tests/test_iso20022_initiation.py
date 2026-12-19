import dataclasses
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from tystio.agent.contracts import Money
from tystio.packs.iso20022.message import _xml_write, initiation
from tystio.packs.iso20022.message.party import Account, Agent, Party, Remittance

CURRENT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
 xsi:schemaLocation="urn:iso:std:iso:20022:tech:xsd:pain.001.001.09 pain.001.001.09.xsd">
 <CstmrCdtTrfInitn>
  <GrpHdr>
   <MsgId>MSG-2026-12-10-001</MsgId>
   <CreDtTm>2026-12-10T09:30:00+01:00</CreDtTm>
   <NbOfTxs>2</NbOfTxs>
   <CtrlSum>1500.50</CtrlSum>
   <InitgPty><Nm>Example GmbH</Nm><Id><OrgId><LEI>529900T8BM49AURSDO55</LEI></OrgId></Id></InitgPty>
  </GrpHdr>
  <PmtInf>
   <PmtInfId>PMT-001</PmtInfId>
   <PmtMtd>TRF</PmtMtd>
   <NbOfTxs>2</NbOfTxs>
   <CtrlSum>1500.50</CtrlSum>
   <ReqdExctnDt><Dt>2026-12-11</Dt></ReqdExctnDt>
   <Dbtr><Nm>Example GmbH</Nm><PstlAdr><TwnNm>Berlin</TwnNm><Ctry>DE</Ctry></PstlAdr></Dbtr>
   <DbtrAcct><Id><IBAN>DE89370400440532013000</IBAN></Id><Ccy>EUR</Ccy></DbtrAcct>
   <DbtrAgt><FinInstnId><BICFI>COBADEFFXXX</BICFI></FinInstnId></DbtrAgt>
   <ChrgBr>SLEV</ChrgBr>
   <CdtTrfTxInf>
    <PmtId><InstrId>INSTR-1</InstrId><EndToEndId>E2E-INVOICE-1</EndToEndId></PmtId>
    <Amt><InstdAmt Ccy="EUR">1000.00</InstdAmt></Amt>
    <CdtrAgt><FinInstnId><BICFI>NWBKGB2L</BICFI></FinInstnId></CdtrAgt>
    <Cdtr>
     <Nm>Example Ltd</Nm>
     <PstlAdr><Ctry>GB</Ctry><AdrLine>1 High Street</AdrLine><AdrLine>London</AdrLine></PstlAdr>
    </Cdtr>
    <CdtrAcct><Id><IBAN>GB82WEST12345698765432</IBAN></Id></CdtrAcct>
    <RmtInf><Ustrd>Invoice 2026-001</Ustrd></RmtInf>
   </CdtTrfTxInf>
   <CdtTrfTxInf>
    <PmtId><EndToEndId>E2E-INVOICE-2</EndToEndId></PmtId>
    <Amt><InstdAmt Ccy="EUR">500.5</InstdAmt></Amt>
    <Cdtr><Nm>Other SARL</Nm><Id><OrgId><Othr><Id>FR-123</Id></Othr></OrgId></Id></Cdtr>
    <CdtrAcct><Id><Othr><Id>00012345</Id></Othr></Id></CdtrAcct>
    <RmtInf><Strd><CdtrRefInf><Ref>RF18539007547034</Ref></CdtrRefInf></Strd></RmtInf>
   </CdtTrfTxInf>
  </PmtInf>
 </CstmrCdtTrfInitn>
</Document>"""

LEGACY = """<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.03">
 <CstmrCdtTrfInitn>
  <GrpHdr><MsgId>M3</MsgId><CreDtTm>2026-12-10T08:00:00</CreDtTm><NbOfTxs>1</NbOfTxs>
   <InitgPty><Nm>Kim</Nm><Id><PrvtId><Othr><Id>P-77</Id></Othr></PrvtId></Id></InitgPty></GrpHdr>
  <PmtInf><PmtInfId>P3</PmtInfId><PmtMtd>TRF</PmtMtd><ReqdExctnDt>2026-12-14</ReqdExctnDt>
   <Dbtr><Nm>Kim</Nm></Dbtr>
   <DbtrAcct><Id><IBAN>NL91ABNA0417164300</IBAN></Id></DbtrAcct>
   <DbtrAgt><FinInstnId><BIC>ABNANL2A</BIC></FinInstnId></DbtrAgt>
   <CdtTrfTxInf><PmtId><EndToEndId>NOTPROVIDED</EndToEndId></PmtId>
    <Amt><InstdAmt Ccy="CHF">20</InstdAmt></Amt>
    <CdtrAgt><FinInstnId><ClrSysMmbId><MmbId>00762</MmbId></ClrSysMmbId><Nm>A Bank</Nm>
     <Othr><Id>NOTPROVIDED</Id></Othr></FinInstnId></CdtrAgt>
    <Cdtr><Nm>Muster AG</Nm></Cdtr>
    <CdtrAcct><Id><IBAN>CH9300762011623852957</IBAN></Id></CdtrAcct>
    <RmtInf><Strd><RfrdDocInf><Nb>1</Nb></RfrdDocInf></Strd></RmtInf>
   </CdtTrfTxInf></PmtInf>
 </CstmrCdtTrfInitn>
</Document>"""

CET = timezone(timedelta(hours=1))


def test_a_current_initiation_is_read_into_typed_values() -> None:
    message = initiation.parse(CURRENT)
    header, (batch,) = message.header, message.payments
    assert message.version == "pain.001.001.09"
    assert (header.message_id, header.created, header.count, header.control_sum) == (
        "MSG-2026-12-10-001",
        datetime(2026, 12, 10, 9, 30, tzinfo=CET),
        2,
        Decimal("1500.50"),
    )
    assert header.initiator == Party(name="Example GmbH", lei="529900T8BM49AURSDO55")
    assert (batch.payment_id, batch.method, batch.count, batch.control_sum, batch.charges) == (
        "PMT-001",
        "TRF",
        2,
        Decimal("1500.50"),
        "SLEV",
    )
    assert batch.execution == date(2026, 12, 11)
    assert batch.debtor == Party(name="Example GmbH", country="DE", town="Berlin")
    assert batch.debtor_account == Account(iban="DE89370400440532013000", currency="EUR")
    assert batch.debtor_agent == Agent(bic="COBADEFFXXX")
    first, second = batch.transfers
    assert (first.end_to_end, first.instruction_id) == ("E2E-INVOICE-1", "INSTR-1")
    assert first.amount == Money(Decimal("1000.00"), "EUR")
    assert first.creditor.lines == ("1 High Street", "London")
    assert first.creditor_account == Account(iban="GB82WEST12345698765432")
    assert first.creditor_agent == Agent(bic="NWBKGB2L")
    assert first.remittance == Remittance(unstructured=("Invoice 2026-001",))
    assert second.amount.amount == Decimal("500.5")
    assert second.creditor.identifier == "FR-123"
    assert second.creditor_account == Account(other="00012345")
    assert second.creditor_agent is None
    assert second.remittance == Remittance(references=("RF18539007547034",))
    assert message.discrepancies == ()


def test_an_older_version_is_read_with_its_own_element_names() -> None:
    message = initiation.parse(LEGACY.encode())
    batch = message.payments[0]
    transfer = batch.transfers[0]
    assert message.version == "pain.001.001.03"
    assert message.header.control_sum is None
    assert message.header.initiator.identifier == "P-77"
    assert batch.execution == date(2026, 12, 14)
    assert batch.debtor_agent.bic == "ABNANL2A"
    assert transfer.creditor_agent == Agent(member="00762", name="A Bank", other="NOTPROVIDED")
    assert transfer.remittance == Remittance()


def test_a_requested_execution_time_is_read_as_a_datetime() -> None:
    timed = CURRENT.replace("<Dt>2026-12-11</Dt>", "<DtTm>2026-12-11T10:00:00Z</DtTm>")
    execution = initiation.parse(timed).payments[0].execution
    assert execution == datetime(2026, 12, 11, 10, tzinfo=UTC)


@pytest.mark.parametrize("version", ["pain.001.001.09", "pain.001.001.03"])
def test_encoded_messages_read_back_the_same(version: str) -> None:
    message = initiation.parse(CURRENT)
    if version.endswith("03"):
        initiator = dataclasses.replace(message.header.initiator, lei=None)
        header = dataclasses.replace(message.header, initiator=initiator)
        message = dataclasses.replace(message, version=version, header=header)
    data = initiation.encode(message)
    assert data.startswith(b"<?xml version='1.0' encoding='utf-8'?>")
    assert (b"<BIC>" in data) is version.endswith("03")
    assert initiation.parse(data) == message


def test_an_older_message_with_an_agent_and_no_bic_round_trips() -> None:
    message = initiation.parse(LEGACY)
    assert initiation.parse(initiation.encode(message)) == message
    cheque = first_transfer(message, creditor_account=None, remittance=None)
    assert b"CdtrAcct" not in initiation.encode(cheque)
    assert initiation.parse(initiation.encode(cheque)) == cheque


def test_typed_input_is_encoded_with_amounts_at_the_currency_places() -> None:
    transfer = initiation.CreditTransfer(
        end_to_end="E2E-1",
        amount=Money(Decimal("12.5"), "EUR"),
        creditor=Party(name="Example Ltd"),
        creditor_account=Account(iban="GB82 WEST 1234 5698 7654 32", currency="gbp"),
    )
    batch = initiation.PaymentBatch(
        payment_id="P-1",
        execution=datetime(2026, 12, 11, 10, tzinfo=CET),
        debtor=Party(name="Example GmbH"),
        debtor_account=Account(iban="DE89370400440532013000"),
        debtor_agent=Agent(other="NOTPROVIDED"),
        transfers=(transfer,),
    )
    header = initiation.GroupHeader(
        "M-1", datetime(2026, 12, 10, 9, tzinfo=CET), 1, Party(name="Example GmbH")
    )
    data = initiation.encode(initiation.Initiation("pain.001.001.09", header, (batch,)))
    assert b'<InstdAmt Ccy="EUR">12.50</InstdAmt>' in data
    assert b"<IBAN>GB82WEST12345698765432</IBAN></Id><Ccy>GBP</Ccy>" in data
    assert b"<DtTm>2026-12-11T10:00:00+01:00</DtTm>" in data
    read = initiation.parse(data).payments[0]
    assert read.execution == batch.execution
    assert read.transfers[0].creditor_account == Account("GB82WEST12345698765432", None, "GBP")


def replaced(message: initiation.Initiation, **changes: Any) -> initiation.Initiation:
    batch = dataclasses.replace(message.payments[0], **changes)
    return dataclasses.replace(message, payments=(batch,))


def first_transfer(message: initiation.Initiation, **changes: Any) -> initiation.Initiation:
    transfer = dataclasses.replace(message.payments[0].transfers[0], **changes)
    return replaced(message, transfers=(transfer, *message.payments[0].transfers[1:]))


WRITE = "^packs/iso20022/message/_xml_write.py: "


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"execution": datetime(2026, 12, 11, 10)}, "ReqdExctnDt: version 03 takes a date"),
        ({"debtor": Party(lei="529900T8BM49AURSDO55")}, "Dbtr: version 03 has no LEI element"),
    ],
)
def test_encoding_version_03_refuses_what_it_cannot_hold(
    change: dict[str, object], error: str
) -> None:
    message = replaced(initiation.parse(LEGACY), **change)
    with pytest.raises(ValueError, match=WRITE + error):
        initiation.encode(message)


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"debtor_account": Account(iban="DE88370400440532013000")}, "IBAN: .*check digits"),
        ({"debtor_agent": Agent(bic="COBADEFF-XX")}, "BIC: 'COBADEFF-XX': not 4 letters"),
        ({"debtor": Party(lei="529900T8BM49AURSDO56")}, "LEI: .*check digits do not match"),
        ({"debtor": Party(country="Germany")}, "Ctry: 'Germany' is not a two-letter"),
        ({"debtor": Party(lines=("x",) * 8)}, "AdrLine: at most 7 address lines"),
        ({"debtor": Party(name="N" * 141)}, "Nm: must be text of 1 to 140 characters"),
        ({"debtor": "Example"}, "Dbtr: must be a Party"),
        ({"debtor_account": "DE89"}, "DbtrAcct: must be an Account"),
        ({"debtor_agent": "COBADEFF"}, "DbtrAgt: must be an Agent"),
        ({"debtor_account": Account(iban="DE89370400440532013000", currency="XAU")}, "Ccy: "),
        ({"payment_id": "P" * 36}, "PmtInfId: must be text of 1 to 35 characters"),
        ({"method": "transfer"}, "PmtMtd: must be a code of three or four capitals"),
        ({"execution": "2026-12-11"}, "ReqdExctnDt: must be a date or a datetime"),
    ],
)
def test_encoding_refuses_values_that_do_not_validate(
    change: dict[str, object], error: str
) -> None:
    message = replaced(initiation.parse(CURRENT), **change)
    with pytest.raises(ValueError, match=WRITE + error):
        initiation.encode(message)


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"amount": Money(Decimal("1000.001"), "EUR")}, "InstdAmt: '1000.001': EUR has 2"),
        ({"remittance": Remittance(unstructured=("u" * 141,))}, "Ustrd: must be text of 1 to 140"),
        ({"remittance": "invoice"}, "RmtInf: must be a Remittance"),
        ({"end_to_end": " "}, "EndToEndId: must be text of 1 to 35"),
    ],
)
def test_encoding_refuses_transfers_that_do_not_validate(
    change: dict[str, object], error: str
) -> None:
    message = initiation.parse(CURRENT)
    if "amount" in change and isinstance(change["amount"], Money):
        message = replaced(message, control_sum=None)
        message = dataclasses.replace(
            message, header=dataclasses.replace(message.header, control_sum=None)
        )
    with pytest.raises(ValueError, match=WRITE + error):
        initiation.encode(first_transfer(message, **change))


def test_encoding_refuses_a_control_sum_beyond_the_decimal_number_format() -> None:
    assert _xml_write.decimal(Decimal("1500.500000")) == "1500.500000"
    assert _xml_write.decimal(Decimal("0.00000000000000001")) == "0.00000000000000001"
    with pytest.raises(ValueError, match=WRITE + "CtrlSum: 0.000000000000000001 has more than 18"):
        _xml_write.decimal(Decimal("0.000000000000000001"))
    with pytest.raises(ValueError, match=WRITE + "CtrlSum: 1{19} has more than 18 digits or 17"):
        _xml_write.decimal(Decimal("1" * 19))


@pytest.mark.parametrize(
    ("shown", "value"),
    [
        ("10.000000", Decimal(10)),
        ("1.12345678901234567", Decimal("1.12345678901234567")),
        ("0.1" + "0" * 30, Decimal("0.1")),
        ("0001500.5", Decimal("1500.5")),
        (".5", Decimal("0.5")),
        ("5.", Decimal(5)),
        ("+5", Decimal(5)),
    ],
)
def test_control_sums_are_read_as_decimal_numbers(shown: str, value: Decimal) -> None:
    message = initiation.parse(
        CURRENT.replace("<CtrlSum>1500.50</CtrlSum>", f"<CtrlSum>{shown}</CtrlSum>")
    )
    assert message.header.control_sum == value


@pytest.mark.parametrize(
    "shown", ["0.000000000000000001", "1" * 19, "1.5E3", ".", "-", "1,5", "1.2.3"]
)
def test_control_sums_beyond_decimal_number_are_refused(shown: str) -> None:
    with pytest.raises(ValueError, match=READ + "GrpHdr/CtrlSum: .* is not a decimal number of at"):
        initiation.parse(
            CURRENT.replace("<CtrlSum>1500.50</CtrlSum>", f"<CtrlSum>{shown}</CtrlSum>", 1)
        )


@pytest.mark.parametrize(
    ("value", "code"),
    [("Bo\x01b", "0001"), ("Bo\ud800b", "D800"), ("\ufffe", "FFFE"), ("a\x0b", "000B")],
)
def test_encoding_refuses_text_xml_cannot_hold(value: str, code: str) -> None:
    message = replaced(initiation.parse(CURRENT), debtor=Party(name=value))
    with pytest.raises(ValueError, match=WRITE + f"Nm: U\\+{code} is a character XML 1.0"):
        initiation.encode(message)
    remitted = first_transfer(initiation.parse(CURRENT), remittance=Remittance((value,)))
    with pytest.raises(ValueError, match=WRITE + f"Ustrd: U\\+{code} is a character XML 1.0"):
        initiation.encode(remitted)


def test_text_xml_allows_is_encoded_and_read_back() -> None:
    name = "Tab\tNew\nline \U0001f600 \ud7ff \ue000"
    message = replaced(initiation.parse(CURRENT), debtor=Party(name=name))
    assert initiation.parse(initiation.encode(message)).payments[0].debtor.name == name


@pytest.mark.parametrize("bic", ["DEUTDE01", "1234DEFF", "DEUTDE1X", "DEUTDEFO", "DEUTDE01XXX"])
def test_version_03_refuses_bics_its_schema_forbids(bic: str) -> None:
    legacy = initiation.parse(LEGACY)
    with pytest.raises(ValueError, match=WRITE + f"BIC: '{bic}': version 03 needs six letters"):
        initiation.encode(replaced(legacy, debtor_agent=Agent(bic=bic)))
    current = replaced(initiation.parse(CURRENT), debtor_agent=Agent(bic=bic))
    assert f"<BICFI>{bic}</BICFI>".encode() in initiation.encode(current)


@pytest.mark.parametrize("bic", ["DEUTDE2H", "DEUTDEFF500", "ABNANL2A"])
def test_version_03_writes_bics_its_schema_allows(bic: str) -> None:
    message = replaced(initiation.parse(LEGACY), debtor_agent=Agent(bic=bic))
    assert f"<BIC>{bic}</BIC>".encode() in initiation.encode(message)


@pytest.mark.parametrize("value", [Decimal("-1"), Decimal("NaN"), "1500.50", 1500])
def test_control_sums_are_written_only_from_decimals_that_are_not_negative(value: object) -> None:
    with pytest.raises(ValueError, match=WRITE + "CtrlSum: must be a finite Decimal"):
        _xml_write.decimal(value)


def test_encoding_refuses_a_created_time_that_is_not_a_datetime() -> None:
    message = initiation.parse(CURRENT)
    header = dataclasses.replace(message.header, created=date(2026, 12, 10))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=WRITE + "CreDtTm: must be a datetime"):
        initiation.encode(dataclasses.replace(message, header=header))


def test_encoding_refuses_totals_that_do_not_reconcile() -> None:
    message = initiation.parse(CURRENT.replace("<NbOfTxs>2</NbOfTxs>", "<NbOfTxs>3</NbOfTxs>", 1))
    with pytest.raises(
        ValueError,
        match="^packs/iso20022/message/initiation.py: GrpHdr/NbOfTxs: declares 3 but the "
        "transfers give 2",
    ):
        initiation.encode(message)


def test_encoding_writes_only_versions_03_and_09() -> None:
    message = dataclasses.replace(initiation.parse(CURRENT), version="pain.001.001.11")
    with pytest.raises(ValueError, match="version: writes only"):
        initiation.encode(message)


def test_messages_must_name_a_supported_version_and_carry_payments() -> None:
    message = initiation.parse(CURRENT)
    with pytest.raises(ValueError, match="initiation.py: version: 'pain.001.001.02' must be one"):
        dataclasses.replace(message, version="pain.001.001.02")
    with pytest.raises(ValueError, match="initiation.py: payments: must be a non-empty tuple"):
        dataclasses.replace(message, payments=())
    with pytest.raises(ValueError, match="initiation.py: transfers: must be a non-empty tuple"):
        replaced(message, transfers=())


READ = "^packs/iso20022/message/_xml_read.py: .*"


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("<MsgId>MSG-2026-12-10-001</MsgId>", "", "CstmrCdtTrfInitn/GrpHdr/MsgId: missing"),
        ("<MsgId>MSG-2026-12-10-001</MsgId>", "<MsgId> </MsgId>", "GrpHdr/MsgId: is empty"),
        ("<PmtMtd>TRF</PmtMtd>", "<PmtMtd>TRF</PmtMtd><PmtMtd>CHK</PmtMtd>", "appears more than"),
        ("T09:30:00+01:00", "", r"CreDtTm: '2026-12-10' is not an ISO date and time"),
        ("2026-12-10T09:30", "2026-02-30T09:30", "CreDtTm: '2026-02-30T09:30:00.01:00' is not a r"),
        ("2026-12-11</Dt>", "11.12.2026</Dt>", r"ReqdExctnDt/Dt: '11.12.2026' is not an ISO date"),
        ("2026-12-11</Dt>", "2026-13-11</Dt>", "ReqdExctnDt/Dt: '2026-13-11' is not a real date"),
        ("<NbOfTxs>2</NbOfTxs>", "<NbOfTxs>two</NbOfTxs>", "NbOfTxs: 'two' is not a number of"),
        ("1500.50</CtrlSum>", "1,500.50</CtrlSum>", "CtrlSum: '1,500.50' is not a decimal"),
        ("1000.00</InstdAmt>", "1E+3</InstdAmt>", r"Amt/InstdAmt: '1E\+3' is not an amount"),
        ("1000.00</InstdAmt>", "1" * 19 + "</InstdAmt>", "at most 18 digits"),
        ('Ccy="EUR">1000', 'Ccy="eur">1000', "InstdAmt: currency 'eur' is not three letters"),
        ('Ccy="EUR">1000', ">1000", "InstdAmt: the Ccy attribute is missing"),
        ("<IBAN>DE89370400440532013000</IBAN>", "", "DbtrAcct/Id/Othr: missing"),
    ],
)
def test_malformed_fields_are_refused_with_their_path(old: str, new: str, error: str) -> None:
    with pytest.raises(ValueError, match=READ + error):
        initiation.parse(CURRENT.replace(old, new, 1))


def test_a_message_without_payments_or_transfers_is_refused() -> None:
    start, end = CURRENT.index("<PmtInf>"), CURRENT.index("</PmtInf>") + len("</PmtInf>")
    with pytest.raises(ValueError, match="initiation.py: CstmrCdtTrfInitn/PmtInf: missing"):
        initiation.parse(CURRENT[:start] + CURRENT[end:])
    start, end = CURRENT.index("<CdtTrfTxInf>"), CURRENT.rindex("</CdtTrfTxInf>") + 14
    with pytest.raises(ValueError, match=r"PmtInf\[0\]/CdtTrfTxInf: missing"):
        initiation.parse(CURRENT[:start] + CURRENT[end:])


def test_another_message_kind_is_refused() -> None:
    other = CURRENT.replace("pain.001.001.09", "pain.002.001.10")
    with pytest.raises(ValueError, match=READ + "data: pain.002.001.10 is not a pain.001 message"):
        initiation.parse(other)


def test_party_values_are_checked_when_built() -> None:
    with pytest.raises(ValueError, match="initiation.py: amount: must be a Money"):
        initiation.CreditTransfer("E2E", "1000.00", Party())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="party.py: account: needs exactly one of iban and other"):
        Account()
    with pytest.raises(ValueError, match="party.py: account: needs exactly one"):
        Account(iban="DE89370400440532013000", other="1")
    with pytest.raises(ValueError, match="party.py: name: must be None or non-empty text"):
        Party(name="")
    with pytest.raises(ValueError, match="party.py: lines: must be a tuple of non-empty strings"):
        Party(lines=["1 High Street"])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="party.py: unstructured: must be a tuple"):
        Remittance(unstructured=("",))


def test_a_private_person_identifier_stays_under_prvtid_on_a_round_trip() -> None:
    person = Party(name="Jane Doe", identifier="ID-123", private=True)
    message = first_transfer(initiation.parse(LEGACY), creditor=person)
    data = initiation.encode(message)
    assert b"<PrvtId><Othr><Id>ID-123</Id></Othr></PrvtId>" in data and b"OrgId" not in data
    assert initiation.parse(data).payments[0].transfers[0].creditor == person


@pytest.mark.parametrize(
    "fields",
    [{"private": True}, {"private": True, "identifier": "x", "lei": "529900T8BM49AURSDO55"}],
)
def test_a_private_party_needs_an_identifier_and_no_lei(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="private: a private person has an identifier"):
        Party(**fields)
    with pytest.raises(ValueError, match="private: must be a bool"):
        Party(identifier="x", private="yes")  # type: ignore[arg-type]


def test_a_control_sum_with_trailing_zeros_is_written_without_them() -> None:
    message = initiation.parse(CURRENT)
    total = message.header.control_sum
    assert total is not None
    padded = total.quantize(Decimal("0.0000001"))
    header = dataclasses.replace(message.header, control_sum=padded)
    data = initiation.encode(dataclasses.replace(message, header=header))
    assert initiation.parse(data).header.control_sum == total
