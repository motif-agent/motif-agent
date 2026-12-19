from typing import Any

from tystio.agent.bridge.http import client
from tystio.agent.sdk.errors import SdkError, install_hint

MODULE = "bridge/anthropic.py"
PROVIDER = "anthropic"
INSTALL_HINT = install_hint("anthropic")


def anthropic_client(ctx: Any, *, provider: str = PROVIDER, **options: Any) -> Any:
    """An ``AsyncAnthropic`` client whose requests go through the provider's mediated client."""
    try:
        from anthropic import AsyncAnthropic
    except ImportError as error:
        raise SdkError(f"{MODULE}: anthropic: package is not installed; {INSTALL_HINT}") from error
    return AsyncAnthropic(http_client=client(ctx, provider), **options)


__all__ = ["PROVIDER", "anthropic_client"]
