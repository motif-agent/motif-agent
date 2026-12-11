from typing import Any

import pytest

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs import iso20022
from motif.packs.iso20022 import _tools

TRANSFER = """<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"><FIToFICstmrCdtTrf>
<GrpHdr><MsgId>P</MsgId><CreDtTm>2026-12-10T10:00:00Z</CreDtTm><NbOfTxs>2</NbOfTxs>
<SttlmInf><SttlmMtd>CLRG</SttlmMtd></SttlmInf></GrpHdr>
<CdtTrfTxInf><PmtId><EndToEndId>E</EndToEndId></PmtId>
<IntrBkSttlmAmt Ccy="EUR">12.50</IntrBkSttlmAmt>
<Dbtr><Nm>A</Nm></Dbtr><DbtrAgt><FinInstnId><BICFI>COBADEFFXXX</BICFI></FinInstnId></DbtrAgt>
<CdtrAgt><FinInstnId><BICFI>ABNANL2A</BICFI></FinInstnId></CdtrAgt><Cdtr><Nm>B</Nm></Cdtr>
</CdtTrfTxInf></FIToFICstmrCdtTrf></Document>"""

STATUS = """<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.002.001.10"><CstmrPmtStsRpt>
<GrpHdr><MsgId>S</MsgId><CreDtTm>2026-12-10T11:00:00</CreDtTm></GrpHdr>
<OrgnlGrpInfAndSts><OrgnlMsgId>M</OrgnlMsgId><OrgnlMsgNmId>pain.001.001.09</OrgnlMsgNmId>
<GrpSts>ACCP</GrpSts></OrgnlGrpInfAndSts></CstmrPmtStsRpt></Document>"""


def test_the_pack_declares_its_name_group_and_tools() -> None:
    pack = iso20022.pack
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "iso20022",
        "protocol",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "iso20022.message.parse",
        "iso20022.totals.reconcile",
        "iso20022.iban.validate",
        "iso20022.bic.validate",
        "iso20022.lei.validate",
        "iso20022.currency.validate",
        "iso20022.amount.validate",
    }


def test_agents_call_the_pack_tools() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(iso20022.pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in iso20022.pack.declarations.tools
    }

    @app.agent
    async def check(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["iso20022.message.parse"], TRANSFER),
            await ctx.tool(tools["iso20022.totals.reconcile"], TRANSFER),
            await ctx.tool(tools["iso20022.iban.validate"], "GB82 WEST 1234 5698 7654 32"),
            await ctx.tool(tools["iso20022.bic.validate"], "COBADEFFXXX"),
            await ctx.tool(tools["iso20022.lei.validate"], "529900T8BM49AURSDO56"),
            await ctx.tool(tools["iso20022.currency.validate"], "krw"),
            await ctx.tool(tools["iso20022.amount.validate"], "1000.5", "KRW"),
        ]

    parsed, found, iban, bic, lei, currency, amount = app.run(check)
    assert parsed["kind"] == "pacs.008"
    assert parsed["message"]["transfers"][0]["amount"] == {"amount": "12.50", "currency": "EUR"}
    assert parsed["message"]["header"]["created"] == "2026-12-10T10:00:00+00:00"
    assert found == [
        {"code": "count_mismatch", "target": "GrpHdr/NbOfTxs", "declared": "2", "actual": "1"}
    ]
    assert iban == {"valid": True, "value": "GB82WEST12345698765432", "reason": None}
    assert bic["valid"] is True
    assert lei == {
        "valid": False,
        "value": "529900T8BM49AURSDO56",
        "reason": "check digits do not match",
    }
    assert currency == {"valid": True, "value": "KRW", "reason": None}
    assert amount == {"valid": False, "value": "1000.5", "reason": "KRW has 0 decimal places"}


async def test_every_message_kind_is_parsed_by_the_message_tool() -> None:
    report = await _tools.parse_message(STATUS)
    assert report["kind"] == "pain.002"
    assert report["message"]["status"] == "ACCP"
    for tool in (
        _tools.parse_message,
        _tools.reconcile_totals,
        _tools.validate_iban,
        _tools.validate_bic,
        _tools.validate_lei,
        _tools.validate_currency,
        _tools.validate_amount,
    ):
        assert tool.__doc__
    assert set(_tools.PARSERS) == set(iso20022.message.Kind)


async def test_tool_inputs_that_are_not_messages_are_prefixed_value_errors() -> None:
    with pytest.raises(ValueError, match="^packs/iso20022/_xml.py: data: malformed XML"):
        await _tools.parse_message("not xml")
    with pytest.raises(ValueError, match="^packs/iso20022/totals.py: message: pain.002 has no"):
        await _tools.reconcile_totals(STATUS)
