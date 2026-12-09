from typing import Any, ClassVar

from motif.agent.blocks.common import BlockInvalid
from motif.agent.core import digest
from motif.agent.sdk import Adapter, OperationKind, json_adapter

type Route = tuple[OperationKind, str, str]


class ResponseInvalid(BlockInvalid): ...


def json_copy(value: Any, module: str, target: str) -> Any:
    try:
        return digest.json_copy(value)
    except (TypeError, ValueError) as error:
        raise ResponseInvalid(f"{module}: {target}: must be a JSON value: {error}") from error


class JsonProvider:
    name: str
    module: ClassVar[str]
    kind: ClassVar[OperationKind]
    action: ClassVar[str]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError(f"{self.module}: name: must be non-empty")

    @property
    def route(self) -> Route:
        return (self.kind, self.name, self.action)

    @property
    def adapter(self) -> Adapter:
        return json_adapter(self.respond)

    async def respond(self, payload: Any) -> Any:
        raise NotImplementedError(f"{self.module}: respond: subclass must implement")

    async def answer_as_runtime(self, payload: Any) -> Any:
        sent = json_copy(payload, self.module, "request")
        return json_copy(await self.respond(sent), self.module, "response")
