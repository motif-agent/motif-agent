import threading
import weakref
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from motif.agent.core.effects.outcome import MediatedContext
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution._internals import runtime_of
from motif.agent.sdk.execution.context import Context

if TYPE_CHECKING:
    import httpx2

    from motif.agent.bridge.transport import MediatedHttp
    from motif.agent.sdk.execution.runtime import Runtime

MODULE = "bridge/http.py"


class ProviderClients:
    def __init__(self, providers: "Mapping[str, MediatedHttp]") -> None:
        self._providers = dict(providers)
        self._open: dict[str, list[httpx2.AsyncClient]] = {}

    def provider(self, name: str) -> "MediatedHttp":
        provider = self._providers.get(name)
        if provider is None:
            raise SdkError(
                f"{MODULE}: provider: '{name}' is not registered; "
                f"available: {sorted(self._providers)}; register it with app.provider(...)"
            )
        return provider

    def client(self, ctx: MediatedContext, name: str, **options: Any) -> "httpx2.AsyncClient":
        _require_active(_run_context(ctx))
        client = self.provider(name).client(ctx, **options)
        self._open.setdefault(ctx.run_id, []).append(client)
        return client

    async def close_run(self, run_id: str) -> None:
        failures: list[BaseException] = []
        for client in self._open.pop(run_id, ()):
            try:
                await client.aclose()
            except BaseException as failure:  # noqa: BLE001 -- close every client; the first failure is raised after
                failures.append(failure)
        if failures:
            raise failures[0]

    def open_count(self, run_id: str) -> int:
        return len(self._open.get(run_id, ()))


_BY_RUNTIME: "weakref.WeakKeyDictionary[Runtime, ProviderClients]" = weakref.WeakKeyDictionary()
_ATTACHING = threading.Lock()


def _run_context(ctx: object) -> Context:
    if not isinstance(ctx, Context):
        raise SdkError(
            f"{MODULE}: ctx: {type(ctx).__name__} is not the context of a run; "
            "make clients with the ctx the run gives"
        )
    return ctx


def attach(runtime: "Runtime", providers: "Mapping[str, MediatedHttp]") -> ProviderClients:
    """The runtime's provider clients, made once and closed with each run; later calls keep them."""
    with _ATTACHING:
        clients = _BY_RUNTIME.get(runtime)
        if clients is None:
            clients = _BY_RUNTIME[runtime] = ProviderClients(providers)
            runtime.add_run_closer(clients.close_run)
    return clients


def clients_of(ctx: Any) -> ProviderClients:
    """The clients the App attached, else those of the providers given to the runtime."""
    runtime = runtime_of(_run_context(ctx))
    clients = _BY_RUNTIME.get(runtime)
    if clients is None and runtime.http_providers:
        clients = attach(runtime, runtime.http_providers)
    if clients is None:
        raise SdkError(
            f"{MODULE}: clients: this run has no HTTP providers; register one with "
            "app.provider(name, origins=[...]) or pass a MediatedHttp to "
            "Runtime.development(providers=[...])"
        )
    return clients


def _require_active(ctx: Context) -> None:
    try:
        ctx._require_active()
    except SdkError as error:
        raise SdkError(
            f"{MODULE}: client: {error}; make clients inside the run, before it closes"
        ) from None


def client(ctx: Any, provider: str, **options: Any) -> "httpx2.AsyncClient":
    """A mediated client for a registered provider; the run closes it when it ends."""
    return clients_of(ctx).client(ctx, provider, **options)


__all__ = ["client"]
