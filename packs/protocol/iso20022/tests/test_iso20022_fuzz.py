from collections.abc import Callable

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from motif.packs.iso20022 import amount, currency
from motif.packs.iso20022.identifier import bic, iban, lei
from motif.packs.iso20022.message import initiation, kind, statement, status, transfer

FUZZ = settings(max_examples=150, derandomize=True, database=None, deadline=None)
NAMESPACE = "urn:iso:std:iso:20022:tech:xsd:"
PIECES = st.sampled_from(
    [
        f'<Document xmlns="{NAMESPACE}pain.001.001.09">',
        f'<Document xmlns="{NAMESPACE}camt.053.001.02">',
        "</Document>",
        "<CstmrCdtTrfInitn>",
        "</CstmrCdtTrfInitn>",
        "<BkToCstmrStmt>",
        "</BkToCstmrStmt>",
        "<GrpHdr><MsgId>M</MsgId><CreDtTm>2026-12-10T09:00:00</CreDtTm>",
        "<NbOfTxs>1</NbOfTxs><InitgPty/></GrpHdr>",
        "<PmtInf>",
        "</PmtInf>",
        "<Stmt><Id>S</Id><Acct><Id><IBAN>X</IBAN></Id></Acct>",
        "</Stmt>",
        "<Ntry><Amt Ccy='EUR'>1</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts></Ntry>",
        '<Amt Ccy="EUR">1e5</Amt>',
        "<CdtTrfTxInf>",
        "</CdtTrfTxInf>",
        "<ReqdExctnDt><Dt>2026-02-30</Dt></ReqdExctnDt>",
        '<!DOCTYPE x [<!ENTITY a "aaaa">]>',
        "&a;",
        "&amp;",
        "<![CDATA[x]]>",
        "<!-- c -->",
        "<?pi x?>",
        "\x00",
        "<",
        ">",
        "글",
    ]
)
PARSERS: tuple[Callable[[str], object], ...] = (
    kind.parse,
    initiation.parse,
    transfer.parse,
    statement.parse,
    status.parse,
)


@FUZZ
@given(pieces=st.lists(PIECES, max_size=30), choice=st.integers(0, len(PARSERS) - 1))
def test_assembled_messages_give_a_result_or_a_value_error(pieces: list[str], choice: int) -> None:
    try:
        PARSERS[choice]("".join(pieces))
    except ValueError:
        pass


@FUZZ
@given(data=st.binary(max_size=200))
def test_arbitrary_bytes_give_a_result_or_a_value_error(data: bytes) -> None:
    with pytest.raises(ValueError, match=r"^packs/iso20022/"):
        kind.parse(data)


@FUZZ
@given(value=st.text(max_size=40))
def test_validators_answer_any_text(value: str) -> None:
    for check in (iban.validate, bic.validate, lei.validate, currency.validate):
        result = check(value)
        assert result.valid is (result.reason is None)
    assert not amount.validate(value, "EUR").valid or value.strip()
