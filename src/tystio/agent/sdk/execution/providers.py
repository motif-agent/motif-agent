from collections.abc import Sequence
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Protocol

from tystio.agent.kernel.checks import is_nonempty_text
from tystio.agent.kernel.effects.outcome import MediatedContext
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.execution.frame import frame_of

if TYPE_CHECKING:
    from tystio.agent.sdk.execution.context import Context

MODULE = "sdk/execution/providers.py"


class HttpProvider(Protocol):
    @property
    def resource(self) -> str: ...

    def client(self, ctx: MediatedContext, **options: Any) -> Any: ...

    async def aclose(self) -> None: ...


def _is_http_provider(provider: object) -> bool:
    client = getattr(provider, "client", None)
    if client is None:
        return False
    if not callable(client) or not is_nonempty_text(getattr(provider, "resource", None)):
        raise SdkError(
            f"{MODULE}: providers: {provider!r} has a client, so it serves HTTP and must have "
            "a callable client(ctx, **options) and a non-empty resource"
        )
    return True


class ProviderClients:
    """The HTTP providers among a runtime's providers and the clients each run opened."""

    def __init__(self, providers: Sequence[Any]) -> None:
        held: dict[str, HttpProvider] = {}
        for provider in providers:
            if not _is_http_provider(provider):
                continue
            if provider.resource in held:
                raise SdkError(f"{MODULE}: providers: '{provider.resource}' is registered twice")
            held[provider.resource] = provider
        self.providers = MappingProxyType(held)
        self._open: dict[str, list[Any]] = {}

    def provider(self, name: str) -> HttpProvider:
        provider = self.providers.get(name)
        if provider is None:
            raise SdkError(
                f"{MODULE}: provider: '{name}' is not registered; "
                f"available: {sorted(self.providers)}; register it with app.provider(...)"
            )
        return provider

    def client(self, ctx: "Context", name: str, **options: Any) -> Any:
        """A client the run closes when it ends, so the run must still be active."""
        frame_of(ctx).require_active()
        client = self.provider(name).client(ctx, **options)
        self._open.setdefault(ctx.run_id, []).append(client)
        return client

    def open_count(self, run_id: str) -> int:
        return len(self._open.get(run_id, ()))

    async def close_run(self, run_id: str) -> None:
        await _close_all(self._open.pop(run_id, ()))

    async def aclose(self) -> None:
        await _close_all(self.providers.values())


async def _close_all(closables: Any) -> None:
    failures: list[BaseException] = []
    for closable in closables:
        try:
            await closable.aclose()
        except BaseException as failure:  # noqa: BLE001 -- close every one; the first failure is raised after
            failures.append(failure)
    if failures:
        raise failures[0]


def run_clients(context: "Context") -> ProviderClients:
    """The provider clients of the runtime that started the run of ``context``."""
    return frame_of(context).services.providers


__all__ = ["HttpProvider", "ProviderClients", "run_clients"]
