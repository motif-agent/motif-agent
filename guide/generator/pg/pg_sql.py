from typing import Any

import psycopg

from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery


def postgres_source(name: str, dsn: str) -> SqlProvider:
    async def query(request: SqlQuery) -> dict[str, Any]:
        async with await psycopg.AsyncConnection.connect(dsn, connect_timeout=5) as connection:
            await connection.set_read_only(True)
            async with connection.cursor() as cursor:
                await cursor.execute(request.sql, dict(request.parameters) or None)
                rows = await cursor.fetchmany(request.maximum_rows)
                columns = [column.name for column in cursor.description or ()]
        return {"columns": columns, "rows": [[_scalar(value) for value in row] for row in rows]}

    return SqlProvider(name, query)


def _scalar(value: Any) -> Any:
    return value if value is None or isinstance(value, str | int | float | bool) else str(value)
