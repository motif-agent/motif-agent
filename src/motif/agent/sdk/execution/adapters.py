import json
from collections.abc import Awaitable, Callable
from typing import Any

from motif.agent.core.mediation.kernel import MODEL_ACTION as MODEL_ACTION
from motif.agent.core.mediation.kernel import Adapter, Operation, json_bytes

JsonFunction = Callable[[Any], Awaitable[Any]]


def json_adapter(function: JsonFunction) -> Adapter:
    async def adapter(content: bytes, operation: Operation) -> bytes:
        return json_bytes(await function(json.loads(content)))

    return adapter
