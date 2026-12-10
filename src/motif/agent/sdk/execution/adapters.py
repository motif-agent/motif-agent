from collections.abc import Awaitable, Callable
from typing import Any

from motif.agent.core.digest import canonical_bytes, strict_json
from motif.agent.core.mediation.kernel import MODEL_ACTION as MODEL_ACTION
from motif.agent.core.mediation.kernel import Adapter, Operation

JsonFunction = Callable[[Any], Awaitable[Any]]


def json_adapter(function: JsonFunction) -> Adapter:
    async def adapter(content: bytes, operation: Operation) -> bytes:
        return canonical_bytes(await function(strict_json(content)))

    return adapter


__all__ = [
    "JsonFunction",
    "MODEL_ACTION",
    "json_adapter",
]
