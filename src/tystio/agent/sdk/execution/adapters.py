from collections.abc import Awaitable, Callable
from typing import Any

from tystio.agent.kernel.digest import canonical_bytes, strict_json
from tystio.agent.kernel.operation import MODEL_ACTION as MODEL_ACTION
from tystio.agent.kernel.operation import Adapter, Operation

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
