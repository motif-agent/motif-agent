from typing import TYPE_CHECKING, Any

from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.context import Context
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.providers import ProviderClients

if TYPE_CHECKING:
    import httpx2

MODULE = "bridge/http.py"


def _run_context(ctx: object) -> Context:
    if not isinstance(ctx, Context):
        raise SdkError(
            f"{MODULE}: ctx: {type(ctx).__name__} is not the context of a run; "
            "make clients with the ctx the run gives"
        )
    return ctx


def clients_of(ctx: Any) -> ProviderClients:
    """The provider clients of the runtime that started the run of ``ctx``."""
    clients = frame_of(_run_context(ctx)).services.providers
    if not clients.providers:
        raise SdkError(
            f"{MODULE}: clients: this run has no HTTP providers; register one with "
            "app.provider(name, origins=[...]) or pass a MediatedHttp to "
            "Runtime.development(providers=[...])"
        )
    return clients


def _require_active(ctx: Context) -> None:
    try:
        frame_of(ctx).require_active()
    except SdkError as error:
        raise SdkError(
            f"{MODULE}: client: {error}; make clients inside the run, before it closes"
        ) from None


def client(ctx: Any, provider: str, **options: Any) -> "httpx2.AsyncClient":
    """A mediated client for a registered provider; the run closes it when it ends."""
    clients = clients_of(ctx)
    _require_active(_run_context(ctx))
    opened: httpx2.AsyncClient = clients.client(ctx, provider, **options)
    return opened


__all__ = ["client"]
