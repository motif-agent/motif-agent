from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from tystio.agent.blocks.repository.master import (
    MasterProvider,
    MasterQuery,
    MasterRecord,
    MasterResponseInvalid,
    lookup_master,
)
from tystio.agent.sdk import Context

MODULE = "blocks/entity/service.py"


@dataclass(frozen=True)
class Linked:
    code: str | None
    name: str | None
    candidates: tuple[MasterRecord, ...]


def passing(records: tuple[MasterRecord, ...], minimum_score: float) -> tuple[MasterRecord, ...]:
    passed = []
    for record in records:
        if record.score is None:
            raise MasterResponseInvalid(
                f"{MODULE}: score: minimum_score needs a score on every record"
            )
        if record.score >= minimum_score:
            passed.append(record)
    return tuple(passed)


def only_candidate(candidates: tuple[MasterRecord, ...]) -> Linked:
    if len({candidate.code for candidate in candidates}) != 1:
        return Linked(None, None, candidates)
    return Linked(candidates[0].code, candidates[0].name, candidates)


async def link_by_master(
    ctx: Context,
    master: MasterProvider,
    mention: str,
    kind: str,
    *,
    minimum_score: float | None,
    parameters: Mapping[str, Any],
) -> Linked:
    records = await lookup_master(ctx, master, MasterQuery(kind, mention, parameters))
    return only_candidate(records if minimum_score is None else passing(records, minimum_score))
