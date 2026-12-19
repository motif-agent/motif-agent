from typing import Any

from tystio.agent.bridge.http import client
from tystio.agent.sdk.errors import SdkError, install_hint

MODULE = "bridge/gemini.py"
PROVIDER = "gemini"
INSTALL_HINT = install_hint("gemini")
ALLOWED_HTTP_OPTIONS = frozenset(
    {
        "api_version",
        "base_url",
        "base_url_resource_scope",
        "extra_body",
        "headers",
        "retry_options",
        "timeout",
    }
)


def gemini_client(ctx: Any, *, provider: str = PROVIDER, **options: Any) -> Any:
    """A ``google.genai`` async client (``Client(...).aio``) over the provider's mediated client."""
    try:
        from google.genai import Client, types
    except ImportError as error:
        raise SdkError(f"{MODULE}: genai: package is not installed; {INSTALL_HINT}") from error
    given = types.HttpOptions.model_validate(options.pop("http_options", None) or {})
    refused = sorted(
        name
        for name in type(given).model_fields
        if name not in ALLOWED_HTTP_OPTIONS and getattr(given, name) is not None
    )
    if refused:
        raise ValueError(
            f"{MODULE}: http_options: {', '.join(refused)} cannot be set; "
            "requests go through the provider's mediated client, so only "
            f"{sorted(ALLOWED_HTTP_OPTIONS)} may be given"
        )
    mediated = given.model_copy(update={"httpx_async_client": client(ctx, provider)})
    return Client(http_options=mediated, **options).aio


__all__ = ["PROVIDER", "gemini_client"]
