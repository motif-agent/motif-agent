"""The OpenDART pack: Korean electronic disclosure (전자공시) from the FSS's OpenDART API.

``from motif.packs import dart``. Register the provider once, include the pack, and call its
blocks from an agent. Each request goes through the provider, so a run permission-checks and
audits it as a ``model_call`` on ``dart.http``, and the API key never appears in the audit::

    app.provider(dart.PROVIDER, origins=[dart.ORIGIN], transport=dart.KeyTransport())
    app.include(dart.pack)

    @app.agent
    async def recent(ctx: Context) -> list[str]:
        page = await dart.filing.fetch(ctx, "00126380", "20240101", "20240331", "A")
        return [found.report_name for found in page.filings]

``filing.fetch`` (block ``dart.filing.fetch``) lists filings; ``statement.fetch`` (block
``dart.statement.fetch``) gives key accounts with ``Decimal`` amounts. The rest of ``filing``
and ``statement``, and ``amount``, ``corporation`` and ``response``, is pure: it builds queries
and reads responses without a network.
"""

from motif.packs.dart import amount, corporation, filing, response, statement, transport
from motif.packs.dart._pack import pack
from motif.packs.dart.transport import ORIGIN, PROVIDER, KeyTransport

__all__ = [
    "ORIGIN",
    "PROVIDER",
    "KeyTransport",
    "amount",
    "corporation",
    "filing",
    "pack",
    "response",
    "statement",
    "transport",
]
