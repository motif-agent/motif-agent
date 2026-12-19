from typing import Any

from tystio.agent.bridge.http import client
from tystio.agent.sdk.errors import SdkError, install_hint

MODULE = "bridge/ollama.py"
PROVIDER = "ollama"
INSTALL_HINT = install_hint("ollama")
OPTIONS = frozenset(
    {"auth", "cookies", "follow_redirects", "headers", "host", "max_redirects", "params", "timeout"}
)


def ollama_client(ctx: Any, *, provider: str = PROVIDER, **options: Any) -> Any:
    """An ollama ``AsyncClient`` over the provider's mediated client; only ``OPTIONS`` are taken."""
    refused = sorted(set(options) - OPTIONS)
    if refused:
        raise ValueError(
            f"{MODULE}: options: {', '.join(refused)} cannot be set, so that no request "
            f"bypasses mediation; use only {sorted(OPTIONS)}"
        )
    try:
        from ollama import AsyncClient

        from tystio.agent.bridge.transport_httpx import httpx_transport
    except ImportError as error:
        raise SdkError(f"{MODULE}: ollama: package is not installed; {INSTALL_HINT}") from error
    # Why: trust_env=False, because httpx mounts environment proxies ahead of the given
    # transport, and a proxied request would leave without mediation.
    transport = httpx_transport(client(ctx, provider))
    return AsyncClient(transport=transport, trust_env=False, **options)


__all__ = ["OPTIONS", "PROVIDER", "ollama_client"]
