"""``KeyTransport`` adds the data.go.kr service key to requests and refuses oversized responses."""

import os
from typing import TYPE_CHECKING, Any

from tystio.packs.business.response import ResponseError

if TYPE_CHECKING:
    import httpx2

MODULE = "packs/business/transport.py"
PROVIDER = "business"
ORIGIN = "https://api.odcloud.kr"
ENVIRONMENT = "DATA_GO_KR_SERVICE_KEY"
KEY_PARAMETER = "serviceKey"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


def _key(key: str | None) -> str:
    found = os.environ.get(ENVIRONMENT, "") if key is None else key
    if not isinstance(found, str) or not found.strip():
        raise ValueError(
            f"{MODULE}: key: give the key as key= or in the {ENVIRONMENT} environment variable"
        )
    if "%" in found:
        raise ValueError(
            f"{MODULE}: key: give the decoded service key; the transport encodes it itself"
        )
    return found.strip()


class KeyTransport:
    """Key from the argument or ``DATA_GO_KR_SERVICE_KEY``; over 10 MiB is refused."""

    def __init__(  # noqa: TYS101 -- the key is what the transport holds
        self, key: str | None = None, *, upstream: Any = None
    ) -> None:
        from tystio.agent.bridge.transport import CredentialTransport

        self._keyed = CredentialTransport(
            key=_key(key),
            query=KEY_PARAMETER,
            max_bytes=MAX_RESPONSE_BYTES,
            upstream=upstream,
        )

    def __repr__(self) -> str:
        return "KeyTransport(key=<hidden>)"

    async def handle_async_request(self, request: "httpx2.Request") -> "httpx2.Response":
        """Oversized bodies raise ``ResponseError``; upstream errors never carry the key."""
        from tystio.agent.bridge.transport import ResponseTooLarge, UpstreamError

        failure: Exception | None = None
        try:
            return await self._keyed.handle_async_request(request)
        except ResponseTooLarge as error:
            failure = ResponseError("too large", f"larger than {error.limit} bytes")
        except UpstreamError as error:
            failure = RuntimeError(f"{MODULE}: upstream: {error.kind}: {error.detail}")
        # Why: raised outside the except block so __context__ stays None; `from None` would
        # still keep the upstream error, which may hold the keyed request, as __context__.
        raise failure

    async def aclose(self) -> None:
        await self._keyed.aclose()


__all__ = ["ENVIRONMENT", "KEY_PARAMETER", "ORIGIN", "PROVIDER", "KeyTransport"]
