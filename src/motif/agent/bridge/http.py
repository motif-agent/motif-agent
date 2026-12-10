import threading
import weakref
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from motif.agent.core.effects.outcome import MediatedContext
from motif.agent.sdk.errors import SdkError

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
        _require_active(run_hooks(ctx))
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


@dataclass(frozen=True)
class RunHooks:
    runtime: "Runtime"
    require_active: Callable[[], None]
    declared: "Mapping[str, MediatedHttp]"


_BY_RUNTIME: "weakref.WeakKeyDictionary[Runtime, ProviderClients]" = weakref.WeakKeyDictionary()
_ATTACHING = threading.Lock()


def run_hooks(ctx: Any) -> RunHooks:
    """The run's runtime, active check and declared providers; any other ``ctx`` is refused."""
    runtime = getattr(ctx, "_runtime", None)
    require_active = getattr(getattr(ctx, "_lifecycle", None), "require_active", None)
    if runtime is None or not callable(require_active):
        raise SdkError(
            f"{MODULE}: ctx: {type(ctx).__name__} is not the context of a run; "
            "make clients with the ctx the run gives"
        )
    return RunHooks(runtime, require_active, getattr(runtime, "_http_providers", {}))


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
    hooks = run_hooks(ctx)
    clients = _BY_RUNTIME.get(hooks.runtime)
    if clients is None and hooks.declared:
        clients = attach(hooks.runtime, hooks.declared)
    if clients is None:
        raise SdkError(
            f"{MODULE}: clients: this run has no HTTP providers; register one with "
            "app.provider(name, origins=[...]) or pass a MediatedHttp to "
            "Runtime.development(providers=[...])"
        )
    return clients


def _require_active(hooks: RunHooks) -> None:
    try:
        hooks.require_active()
    except SdkError as error:
        raise SdkError(
            f"{MODULE}: client: {error}; make clients inside the run, before it closes"
        ) from None


def client(ctx: Any, provider: str, **options: Any) -> "httpx2.AsyncClient":
    """A mediated client for a registered provider; the run closes it when it ends."""
    return clients_of(ctx).client(ctx, provider, **options)


__all__ = ["client"]
