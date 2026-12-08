import os
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from motif.packs.dart.response import ResponseError

if TYPE_CHECKING:
    import httpx2

MODULE = "packs/dart/transport.py"
PROVIDER = "dart"
ORIGIN = "https://opendart.fss.or.kr"
ENVIRONMENT = "DART_API_KEY"
KEY_PARAMETER = "crtfc_key"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
BODY_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})


class KeyTransport:
    """Key from the argument or ``DART_API_KEY``; bodies over 10 MiB are refused; caller closes."""

    def __init__(self, key: str | None = None, *, upstream: Any = None) -> None:
        found = os.environ.get(ENVIRONMENT, "") if key is None else key
        if not isinstance(found, str) or not found.strip():
            raise ValueError(
                f"{MODULE}: key: give the OpenDART key as key= or in the {ENVIRONMENT} "
                "environment variable"
            )
        self._key = found.strip()
        self._upstream = upstream

    def __repr__(self) -> str:
        return "KeyTransport(key=<hidden>)"

    def _sender(self) -> Any:
        if self._upstream is None:
            from motif.agent.bridge.transport import EnvironmentTransport

            self._upstream = EnvironmentTransport()
        return self._upstream

    def _hidden(self, text: str) -> str:
        return text.replace(self._key, "<hidden>").replace(quote(self._key, safe=""), "<hidden>")

    async def _sent(self, request: "httpx2.Request") -> "httpx2.Response":
        import httpx2

        keyed = httpx2.Request(
            request.method,
            request.url.copy_set_param(KEY_PARAMETER, self._key),
            headers=request.headers,
            content=request.content,
            extensions=request.extensions,
        )
        reply: httpx2.Response = await self._sender().handle_async_request(keyed)
        try:
            declared = reply.headers.get("content-length", "").strip().lstrip("0")
            digits = declared.isascii() and declared.isdigit()
            if digits and (len(declared) > 9 or int(declared) > MAX_RESPONSE_BYTES):
                raise ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
            body = bytearray()
            async for chunk in reply.aiter_bytes():
                body += chunk
                if len(body) > MAX_RESPONSE_BYTES:
                    raise ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
        finally:
            await reply.aclose()
        headers = [
            (name, value)
            for name, value in reply.headers.multi_items()
            if name.lower() not in BODY_HEADERS
        ]
        return httpx2.Response(
            reply.status_code, headers=headers, content=bytes(body), request=request
        )

    async def handle_async_request(self, request: "httpx2.Request") -> "httpx2.Response":
        """Errors from the upstream are raised again as new ones without the keyed request."""
        import httpx2

        failure: Exception | None = None
        try:
            return await self._sent(request)
        except ResponseError as error:
            failure = ResponseError(error.status, error.message)
        except httpx2.RequestError as error:
            failure = type(error)(self._hidden(str(error)))
        except ValueError as error:
            failure = ValueError(self._hidden(str(error)))
        except Exception as error:  # noqa: BLE001
            failure = RuntimeError(
                f"{MODULE}: upstream: {type(error).__name__}: {self._hidden(str(error))}"
            )
        raise failure

    async def aclose(self) -> None:
        if self._upstream is not None:
            await self._upstream.aclose()


__all__ = ["ENVIRONMENT", "KEY_PARAMETER", "ORIGIN", "PROVIDER", "KeyTransport"]
