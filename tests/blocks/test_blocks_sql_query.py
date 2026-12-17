import sqlite3
from collections.abc import Iterator, Mapping
from typing import Any, cast

import pytest

from block_fakes import running
from motif.agent.blocks import sql
from motif.agent.blocks.repository.sql import (
    SQL_ACTION,
    Rows,
    SqlProvider,
    SqlQuery,
    SqlResponseInvalid,
)
from motif.agent.blocks.sql import SqlInvalid, SqlPolicy
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import OperationKind

POLICY = SqlPolicy(
    frozenset({"orders", "customers"}),
    dialect="sqlite",
    columns={"customers": frozenset({"id", "name"})},
    maximum_limit=50,
)


class Database:
    def __init__(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.executescript(
            """
            CREATE TABLE orders (id INTEGER, customer_id INTEGER, total REAL, note TEXT);
            CREATE TABLE customers (id INTEGER, name TEXT, password TEXT);
            CREATE TABLE secrets (value TEXT);
            INSERT INTO orders VALUES (1, 1, 10.5, 'first'), (2, 1, 20.0, NULL), (3, 2, 7.0, 'x');
            INSERT INTO customers VALUES (1, 'Kim', 'pw1'), (2, 'Lee', 'pw2');
            INSERT INTO secrets VALUES ('top');
            """
        )
        self.queries: list[SqlQuery] = []

    async def query(self, query: SqlQuery) -> Mapping[str, Any]:
        self.queries.append(query)
        cursor = self.connection.execute(query.sql, dict(query.parameters))
        rows = cursor.fetchmany(query.maximum_rows)
        return {
            "columns": [description[0] for description in cursor.description],
            "rows": [list(row) for row in rows],
        }

    def provider(self) -> SqlProvider:
        return SqlProvider("warehouse", self.query)


@pytest.fixture
def database() -> Iterator[Database]:
    opened = Database()
    yield opened
    opened.connection.close()


async def test_sql_query_runs_a_permitted_select_on_sqlite(database: Database) -> None:
    source = database.provider()
    statement = (
        "SELECT id, total, note FROM orders WHERE customer_id = :customer ORDER BY id LIMIT 10"
    )
    async with running(source) as ctx:
        rows = await sql.query(
            ctx, statement, source=source, policy=POLICY, parameters={"customer": 1}
        )
    assert rows == Rows(("id", "total", "note"), ((1, 10.5, "first"), (2, 20.0, None)))
    assert database.queries == [SqlQuery(statement, 100, {"customer": 1})]
    assert source.route == (OperationKind.INVOKE, "warehouse", SQL_ACTION)


async def test_sql_query_joins_permitted_columns_and_caps_rows(database: Database) -> None:
    source = database.provider()
    statement = (
        "SELECT c.name, SUM(o.total) AS spent FROM orders AS o JOIN customers AS c "
        "ON o.customer_id = c.id GROUP BY c.name ORDER BY spent DESC LIMIT 50"
    )
    async with running(source) as ctx:
        rows = await sql.query(ctx, statement, source=source, policy=POLICY, maximum_rows=1)
    assert rows == Rows(("name", "spent"), (("Kim", 30.5),))
    assert database.queries[0].maximum_rows == 1


@pytest.mark.parametrize(
    ("statement", "violation"),
    [
        ("DELETE FROM orders", "not_a_select"),
        ("UPDATE orders SET total = 0 LIMIT 1", "not_a_select"),
        ("DROP TABLE orders", "not_a_select"),
        ("SELECT value FROM secrets LIMIT 1", "table_not_allowed"),
        ("SELECT password FROM customers LIMIT 1", "column_not_allowed"),
        ("SELECT * FROM customers LIMIT 1", "column_not_allowed"),
        ("SELECT id FROM orders", "limit_missing_or_too_large"),
        ("SELECT id FROM orders LIMIT 51", "limit_missing_or_too_large"),
        ("SELECT id FROM orders LIMIT 1; DELETE FROM orders", "multiple_statements"),
        ("SELECT id FROM orders LIMIT 1 -- note", "comment_not_allowed"),
        ("SELECT load_extension('x') FROM orders LIMIT 1", "function_not_allowed"),
        ("SELEC id FRM orders", "not_parsable"),
        ("", "not_parsable"),
    ],
)
async def test_sql_query_refuses_policy_violations_before_execution(
    database: Database, statement: str, violation: str
) -> None:
    source = database.provider()
    async with running(source) as ctx:
        with pytest.raises(SqlInvalid, match="blocks/sql/service.py: sql: ") as raised:
            await sql.query(ctx, statement, source=source, policy=POLICY)
    assert violation in raised.value.violations
    assert database.queries == []
    assert database.connection.execute("SELECT COUNT(*) FROM orders").fetchone() == (3,)


async def test_sql_query_validates_maximum_rows_and_mediation(database: Database) -> None:
    source = database.provider()
    async with running(source) as ctx:
        with pytest.raises(ValueError, match="maximum_rows: must be at least 1"):
            await sql.query(
                ctx, "SELECT id FROM orders LIMIT 1", source=source, policy=POLICY, maximum_rows=0
            )
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await sql.query(ctx, "SELECT id FROM orders LIMIT 1", source=source, policy=POLICY)
    assert database.queries == []


class Canned:
    def __init__(self, response: Any) -> None:
        self.response = response

    async def query(self, query: SqlQuery) -> Mapping[str, Any]:
        return cast(Mapping[str, Any], self.response)


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ([], "must be a JSON object"),
        ({"rows": []}, "columns: must be a list of strings"),
        ({"columns": ["a", 1], "rows": []}, "columns: must be a list of strings"),
        ({"columns": ["a"]}, "rows: must be a list"),
        ({"columns": ["a"], "rows": [[1]] * 3}, "more rows than maximum_rows"),
        ({"columns": ["a"], "rows": [[1, 2]]}, "every row must be a list as long as columns"),
        ({"columns": ["a"], "rows": [{"a": 1}]}, "every row must be a list as long as columns"),
        ({"columns": ["a"], "rows": [[[1]]]}, "every value must be a scalar"),
        ({"columns": ["a"], "rows": [[{"x": 1}]]}, "every value must be a scalar"),
    ],
)
async def test_sql_query_refuses_a_malformed_source_response(response: Any, message: str) -> None:
    source = SqlProvider("warehouse", Canned(response).query)
    async with running(source) as ctx:
        with pytest.raises(SqlResponseInvalid, match=message):
            await sql.query(
                ctx, "SELECT id FROM orders LIMIT 2", source=source, policy=POLICY, maximum_rows=2
            )


async def test_sql_query_accepts_scalar_values_of_every_kind() -> None:
    response = {"columns": ["a", "b", "c", "d"], "rows": [[None, "s", 1, 1.5]]}
    source = SqlProvider("warehouse", Canned(response).query)
    async with running(source) as ctx:
        rows = await sql.query(ctx, "SELECT id FROM orders LIMIT 1", source=source, policy=POLICY)
    assert rows.rows == ((None, "s", 1, 1.5),)


def test_sql_provider_needs_a_name() -> None:
    with pytest.raises(
        ValueError, match="blocks/repository/sql.py: name: must be a non-empty string"
    ):
        SqlProvider("", Canned({}).query)
