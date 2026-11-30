from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.common import object_response
from motif.agent.blocks.repository.provider import JsonProvider, ResponseInvalid
from motif.agent.sdk import Context, OperationKind

SQL_ACTION = "query"


class SqlResponseInvalid(ResponseInvalid): ...


@dataclass(frozen=True)
class SqlQuery:
    sql: str
    maximum_rows: int
    parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Rows:
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]


Query = Callable[[SqlQuery], Awaitable[Mapping[str, Any] | Rows]]


@dataclass(frozen=True)
class SqlProvider(JsonProvider):
    name: str
    query: Query
    module: ClassVar[str] = "blocks/repository/sql.py"
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = SQL_ACTION

    async def respond(self, payload: Any) -> Any:
        found = await self.query(
            SqlQuery(payload["sql"], payload["maximum_rows"], payload["parameters"])
        )
        if isinstance(found, Rows):
            return {"columns": list(found.columns), "rows": [list(row) for row in found.rows]}
        return found

    async def probe(self, query: SqlQuery) -> Rows:
        return rows_of(await self.answer_as_runtime(query_payload(query)), query.maximum_rows)


def columns_from(names: Any) -> tuple[str, ...]:
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise SqlResponseInvalid("blocks/repository/sql.py: columns: must be a list of strings")
    return tuple(names)


def row_from(values: Any, width: int) -> tuple[Any, ...]:
    if not isinstance(values, list) or len(values) != width:
        raise SqlResponseInvalid(
            "blocks/repository/sql.py: rows: every row must be a list as long as columns"
        )
    if not all(value is None or isinstance(value, str | int | float) for value in values):
        raise SqlResponseInvalid("blocks/repository/sql.py: rows: every value must be a scalar")
    return tuple(values)


def query_payload(query: SqlQuery) -> dict[str, Any]:
    return {
        "sql": query.sql,
        "maximum_rows": query.maximum_rows,
        "parameters": dict(query.parameters),
    }


def rows_of(response: Any, maximum_rows: int) -> Rows:
    response = object_response(response, SqlResponseInvalid, "blocks/repository/sql.py")
    columns = columns_from(response.get("columns"))
    entries = response.get("rows")
    if not isinstance(entries, list):
        raise SqlResponseInvalid("blocks/repository/sql.py: rows: must be a list")
    if len(entries) > maximum_rows:
        raise SqlResponseInvalid(
            "blocks/repository/sql.py: rows: source returned more rows than maximum_rows"
        )
    return Rows(columns, tuple(row_from(entry, len(columns)) for entry in entries))


async def run_query(ctx: Context, provider: SqlProvider, query: SqlQuery) -> Rows:
    payload = query_payload(query)
    response = await ctx.invoke(OperationKind.INVOKE, provider.name, SQL_ACTION, payload)
    return rows_of(response, query.maximum_rows)
