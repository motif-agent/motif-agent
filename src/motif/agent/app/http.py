import weakref
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from motif.agent.core.effects import MediatedContext
from motif.agent.sdk.errors import SdkError

if TYPE_CHECKING:
    import httpx2

    from motif.agent.bridge.transport import MediatedHttp
    from motif.agent.sdk.execution.runtime import Runtime

MODULE = "app/http.py"
ANTHROPIC_PROVIDER = "anthropic"
ANTHROPIC_HINT = "install the anthropic extra: pip install 'motif-agent[anthropic]'"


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
        _require_active(ctx)
        client = self.provider(name).client(ctx, **options)
        self._open.setdefault(ctx.run_id, []).append(client)
        return client

    async def close_run(self, run_id: str) -> None:
        failures: list[BaseException] = []
        for client in self._open.pop(run_id, ()):
            try:
                await client.aclose()
            except BaseException as failure:  # noqa: BLE001
                failures.append(failure)
        if failures:
            raise failures[0]

    def open_count(self, run_id: str) -> int:
        return len(self._open.get(run_id, ()))


_BY_RUNTIME: "weakref.WeakKeyDictionary[Runtime, ProviderClients]" = weakref.WeakKeyDictionary()


def attach(runtime: "Runtime", clients: ProviderClients) -> None:
    _BY_RUNTIME[runtime] = clients
    runtime.add_run_closer(clients.close_run)


async def close_run(runtime: "Runtime", run_id: str) -> None:
    clients = _BY_RUNTIME.get(runtime)
    if clients is not None:
        await clients.close_run(run_id)


def _require_active(ctx: MediatedContext) -> None:
    lifecycle = getattr(ctx, "_lifecycle", None)
    try:
        if lifecycle is not None:
            lifecycle.require_active()
    except SdkError as error:
        raise SdkError(
            f"{MODULE}: client: {error}; make clients inside the run, before it closes"
        ) from None


def clients_of(ctx: Any) -> ProviderClients:
    runtime = ctx._runtime
    clients = _BY_RUNTIME.get(runtime)
    if clients is None and runtime._http_providers:
        clients = ProviderClients(runtime._http_providers)
        attach(runtime, clients)
    if clients is None:
        raise SdkError(
            f"{MODULE}: clients: this run has no HTTP providers; register one with "
            "app.provider(name, origins=[...]) or pass a MediatedHttp to "
            "Runtime.development(providers=[...])"
        )
    return clients


class HttpHandle:
    def __init__(self, name: str) -> None:
        self.name = name

    def client(self, ctx: Any, **options: Any) -> "httpx2.AsyncClient":
        return clients_of(ctx).client(ctx, self.name, **options)


def anthropic_client(ctx: Any, provider: str = ANTHROPIC_PROVIDER, **options: Any) -> Any:
    try:
        from anthropic import AsyncAnthropic
    except ImportError as error:
        raise SdkError(
            f"{MODULE}: anthropic: package is not installed; {ANTHROPIC_HINT}"
        ) from error
    return AsyncAnthropic(http_client=HttpHandle(provider).client(ctx), **options)
