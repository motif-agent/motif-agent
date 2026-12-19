"""``KeyTransport`` adds the KOSIS key to requests and refuses oversized responses."""

from typing import TYPE_CHECKING, Any

from tystio.packs.kosis.response import ResponseError

if TYPE_CHECKING:
    import httpx2

MODULE = "packs/kosis/transport.py"
PROVIDER = "kosis"
ORIGIN = "https://kosis.kr"
ENVIRONMENT = "KOSIS_API_KEY"
KEY_PARAMETER = "apiKey"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


class KeyTransport:
    """Key from the argument or ``KOSIS_API_KEY``; bodies over 10 MiB are refused; caller closes."""

    def __init__(  # noqa: TYS101 -- the key is what the transport holds
        self, key: str | None = None, *, upstream: Any = None
    ) -> None:
        from tystio.agent.bridge.transport import CredentialTransport

        self._keyed = CredentialTransport(
            key=key,
            variable=ENVIRONMENT,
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
