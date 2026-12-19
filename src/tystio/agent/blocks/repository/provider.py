from typing import Any, ClassVar

from tystio.agent.blocks.common import BlockInvalid
from tystio.agent.kernel import digest
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.sdk import Adapter, Context, OperationKind, json_adapter

type Route = tuple[OperationKind, str, str]


class ResponseInvalid(BlockInvalid): ...


def response_json(value: Any, module: str, target: str) -> Any:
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
        require_nonempty_text(self.module, "name", self.name)

    @property
    def route(self) -> Route:
        return (self.kind, self.name, self.action)

    @property
    def adapter(self) -> Adapter:
        return json_adapter(self.respond)

    async def respond(self, payload: Any) -> Any:
        raise NotImplementedError(f"{self.module}: respond: subclass must implement")

    async def answer_as_runtime(self, payload: Any) -> Any:
        sent = response_json(payload, self.module, "request")
        return response_json(await self.respond(sent), self.module, "response")


async def invoke_provider(ctx: Context, provider: JsonProvider, payload: Any) -> Any:
    return await ctx.invoke(provider.kind, provider.name, provider.action, payload)
