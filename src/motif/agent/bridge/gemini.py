from typing import Any

from motif.agent.bridge.http import client
from motif.agent.sdk.errors import SdkError, install_hint

MODULE = "bridge/gemini.py"
PROVIDER = "gemini"
INSTALL_HINT = install_hint("gemini")
CLIENT_FIELDS = (
    "aiohttp_client",
    "async_client_args",
    "client_args",
    "httpx_async_client",
    "httpx_client",
)


def gemini_client(ctx: Any, *, provider: str = PROVIDER, **options: Any) -> Any:
    """A ``google.genai`` async client (``Client(...).aio``) over the provider's mediated client."""
    try:
        from google.genai import Client, types
    except ImportError as error:
        raise SdkError(f"{MODULE}: genai: package is not installed; {INSTALL_HINT}") from error
    given = types.HttpOptions.model_validate(options.pop("http_options", None) or {})
    refused = [name for name in CLIENT_FIELDS if getattr(given, name) is not None]
    if refused:
        raise ValueError(
            f"{MODULE}: http_options: {', '.join(refused)} cannot be set; "
            "requests go through the provider's mediated client"
        )
    mediated = given.model_copy(update={"httpx_async_client": client(ctx, provider)})
    return Client(http_options=mediated, **options).aio


__all__ = ["PROVIDER", "gemini_client"]
