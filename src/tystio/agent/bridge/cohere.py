from typing import Any

from tystio.agent.bridge.http import client
from tystio.agent.sdk.errors import SdkError, install_hint

MODULE = "bridge/cohere.py"
PROVIDER = "cohere"
INSTALL_HINT = install_hint("cohere")


def cohere_client(ctx: Any, *, provider: str = PROVIDER, **options: Any) -> Any:
    """An ``AsyncClientV2`` whose requests go through the provider's mediated client."""
    try:
        import httpx
        from cohere import AsyncClientV2

        from tystio.agent.bridge.transport_httpx import httpx_transport
    except ImportError as error:
        raise SdkError(f"{MODULE}: cohere: package is not installed; {INSTALL_HINT}") from error
    # Why: trust_env=False, because httpx mounts environment proxies ahead of the given
    # transport, and a proxied request would leave without mediation.
    mediated = httpx.AsyncClient(transport=httpx_transport(client(ctx, provider)), trust_env=False)
    return AsyncClientV2(httpx_client=mediated, **options)


__all__ = ["PROVIDER", "cohere_client"]
