from typing import Any, NoReturn

from tystio.agent.bridge.http import client
from tystio.agent.sdk.errors import SdkError, install_hint

MODULE = "bridge/mistral.py"
PROVIDER = "mistral"
INSTALL_HINT = install_hint("mistral")


def _unmediated(*args: object, **kwargs: object) -> NoReturn:
    raise SdkError(
        f"{MODULE}: client: synchronous calls are not mediated; "
        "use the async methods, such as chat.complete_async"
    )


class _AsyncOnly:
    # Why: Mistral makes its own synchronous client when given none, and a call on it
    # would leave unmediated; this stand-in refuses every synchronous request instead.
    build_request = staticmethod(_unmediated)
    send = staticmethod(_unmediated)

    def close(self) -> None:
        return None


def mistral_client(ctx: Any, *, provider: str = PROVIDER, **options: Any) -> Any:
    """A ``Mistral`` client whose async methods go through the provider's mediated client."""
    try:
        from mistralai.client import Mistral
    except ImportError as error:
        raise SdkError(f"{MODULE}: mistralai: package is not installed; {INSTALL_HINT}") from error
    return Mistral(client=_AsyncOnly(), async_client=client(ctx, provider), **options)


__all__ = ["PROVIDER", "mistral_client"]
