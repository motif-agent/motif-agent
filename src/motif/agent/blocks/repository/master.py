from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.common import float_of, object_response
from motif.agent.blocks.repository.provider import JsonProvider, ResponseInvalid
from motif.agent.blocks.values import json_value
from motif.agent.sdk import Context, OperationKind, VerificationCalls

MASTER_ACTION = "lookup"
RECORDS_FIELD = "records"


class MasterResponseInvalid(ResponseInvalid): ...


@dataclass(frozen=True)
class MasterQuery:
    kind: str
    mention: str
    parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MasterRecord:
    code: str
    name: str
    score: float | None = None


Lookup = Callable[[MasterQuery], Awaitable[Mapping[str, Any] | Sequence[MasterRecord]]]


@dataclass(frozen=True)
class MasterProvider(JsonProvider):
    name: str
    lookup: Lookup
    module: ClassVar[str] = "blocks/repository/master.py"
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = MASTER_ACTION

    async def respond(self, payload: Any) -> Any:
        found = await self.lookup(
            MasterQuery(payload["kind"], payload["mention"], payload["parameters"])
        )
        if not isinstance(found, list | tuple):
            return found
        return {RECORDS_FIELD: json_value(list(found))}

    async def probe(self, query: MasterQuery) -> tuple[MasterRecord, ...]:
        return records_of(await self.answer_as_runtime(query_payload(query)))


def score_of(value: Any) -> float | None:
    if value is None:
        return None
    number = float_of(value)
    if number is None:
        raise MasterResponseInvalid("blocks/repository/master.py: score: must be a number")
    return number


def record_of(described: Any) -> MasterRecord:
    if not isinstance(described, dict):
        raise MasterResponseInvalid("blocks/repository/master.py: record: must be a JSON object")
    code, name = described.get("code"), described.get("name")
    if not isinstance(code, str) or not code:
        raise MasterResponseInvalid("blocks/repository/master.py: code: must be a non-empty string")
    if not isinstance(name, str):
        raise MasterResponseInvalid("blocks/repository/master.py: name: must be a string")
    return MasterRecord(code, name, score_of(described.get("score")))


def query_payload(query: MasterQuery) -> dict[str, Any]:
    return {"kind": query.kind, "mention": query.mention, "parameters": dict(query.parameters)}


def records_of(response: Any) -> tuple[MasterRecord, ...]:
    response = object_response(response, MasterResponseInvalid, "blocks/repository/master.py")
    described = response.get(RECORDS_FIELD)
    if not isinstance(described, list):
        raise MasterResponseInvalid(
            f"blocks/repository/master.py: records: '{RECORDS_FIELD}' must be a list"
        )
    return tuple(record_of(record) for record in described)


async def lookup_master(
    ctx: Context, provider: MasterProvider, query: MasterQuery
) -> tuple[MasterRecord, ...]:
    payload = query_payload(query)
    return records_of(await ctx.invoke(OperationKind.INVOKE, provider.name, MASTER_ACTION, payload))


async def lookup_master_in_verification(
    calls: VerificationCalls, provider: MasterProvider, query: MasterQuery
) -> tuple[MasterRecord, ...]:
    return records_of(await calls.lookup(provider.name, MASTER_ACTION, query_payload(query)))
