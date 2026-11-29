from typing import Any, ClassVar

from motif.agent.sdk import Adapter, OperationKind, json_adapter

type Route = tuple[OperationKind, str, str]


class JsonProvider:
    name: str
    module: ClassVar[str]
    kind: ClassVar[OperationKind]
    action: ClassVar[str]

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError(f"{self.module}: name: must be non-empty")

    @property
    def route(self) -> Route:
        return (self.kind, self.name, self.action)

    @property
    def adapter(self) -> Adapter:
        return json_adapter(self.respond)

    async def respond(self, payload: Any) -> Any:
        raise NotImplementedError(f"{self.module}: respond: subclass must implement")
