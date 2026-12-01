import sqlite3
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import pytest

from block_fakes import EventLog, running, scripted
from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery
from motif.agent.blocks.text_to_sql import SqlInvalid, SqlPolicy, SqlPolicyVerifier
from motif.agent.recipes.safe_sql import ask_database
from motif.agent.sdk import Context, ReleaseDecision, ReleaseResult, Runtime, agent

POLICY = SqlPolicy(
    frozenset({"orders"}),
    dialect="sqlite",
    columns={"orders": frozenset({"id", "total", "status"})},
    maximum_limit=1000,
)
PAID = "SELECT id, total FROM orders WHERE status = 'paid' ORDER BY id LIMIT 1000"


class Warehouse:
    def __init__(self, orders: int = 3) -> None:
        self.queries: list[SqlQuery] = []
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute("CREATE TABLE orders (id INTEGER, total TEXT, status TEXT)")
        self.connection.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)",
            [(n, f"{n}.50", "paid" if n % 3 else "refunded") for n in range(1, orders + 1)],
        )

    async def query(self, query: SqlQuery) -> Mapping[str, Any]:
        self.queries.append(query)
        cursor = self.connection.execute(query.sql)
        return {
            "columns": [column[0] for column in cursor.description],
            "rows": [list(row) for row in cursor.fetchmany(query.maximum_rows)],
        }

    def provider(self) -> SqlProvider:
        return SqlProvider("warehouse", self.query)


@pytest.fixture
def warehouses() -> Iterator[Callable[..., Warehouse]]:
    opened: list[Warehouse] = []

    def opening(orders: int = 3) -> Warehouse:
        opened.append(Warehouse(orders))
        return opened[-1]

    yield opening
    for warehouse in opened:
        warehouse.connection.close()


async def test_the_answer_is_released_with_its_sql_checked_against_the_policy(
    warehouses: Callable[..., Warehouse],
) -> None:
    writer = scripted({"sql": PAID}, name="sql")
    warehouse = warehouses()
    source = warehouse.provider()

    @agent(requires=["report.sql"])
    async def report(ctx: Context) -> ReleaseResult:
        found = await ask_database(
            ctx, "paid orders", model=writer.provider, source=source, policy=POLICY
        )
        return await ctx.release(found.value, evidence=found.evidence)

    runtime = Runtime.development(
        providers=[writer.provider, source],
        agents=[report],
        verifiers=[SqlPolicyVerifier("report.sql", POLICY)],
    )
    async with runtime.run("report") as ctx:
        result = await report(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {
        "sql": PAID,
        "columns": ["id", "total"],
        "rows": [[1, "1.50"], [2, "2.50"]],
        "truncated": False,
    }
    assert writer.requests[0].parameters["schema"] == {"orders": ["id", "status", "total"]}


async def test_more_rows_than_allowed_are_cut_and_marked_truncated(
    warehouses: Callable[..., Warehouse],
) -> None:
    writer = scripted({"sql": PAID}, name="sql")
    warehouse = warehouses(orders=30)
    source = warehouse.provider()
    log = EventLog()
    async with running(writer.provider, source, log=log) as ctx:
        found = await ask_database(
            ctx, "paid", model=writer.provider, source=source, policy=POLICY, maximum_rows=5
        )
    assert found.truncated and len(found.rows.rows) == 5
    assert warehouse.queries[0].maximum_rows == 6
    assert found.records()[0] == {"id": 1, "total": "1.50"}
    assert {"role": "safe_sql", "rows": "truncated"} in log.block_annotations()


async def test_exactly_the_allowed_number_of_rows_is_not_truncated(
    warehouses: Callable[..., Warehouse],
) -> None:
    writer = scripted({"sql": PAID}, name="sql")
    source = warehouses(orders=3).provider()
    async with running(writer.provider, source) as ctx:
        found = await ask_database(
            ctx, "paid", model=writer.provider, source=source, policy=POLICY, maximum_rows=2
        )
    assert not found.truncated and len(found.rows.rows) == 2


async def test_no_matching_rows_is_an_empty_answer(warehouses: Callable[..., Warehouse]) -> None:
    sql = "SELECT id FROM orders WHERE status = 'lost' LIMIT 10"
    writer = scripted({"sql": sql}, name="sql")
    source = warehouses().provider()
    async with running(writer.provider, source) as ctx:
        found = await ask_database(ctx, "lost", model=writer.provider, source=source, policy=POLICY)
    assert found.empty and found.records() == [] and found.rows.columns == ("id",)


async def test_forbidden_sql_is_retried_and_never_reaches_the_database(
    warehouses: Callable[..., Warehouse],
) -> None:
    writer = scripted(
        {"sql": "DELETE FROM orders"}, {"sql": "SELECT password FROM users LIMIT 1"}, name="sql"
    )
    warehouse = warehouses()
    source = warehouse.provider()
    async with running(writer.provider, source) as ctx:
        with pytest.raises(SqlInvalid, match="table_not_allowed"):
            await ask_database(ctx, "x", model=writer.provider, source=source, policy=POLICY)
    assert writer.calls == 2 and warehouse.queries == []


async def test_a_database_error_is_raised_not_turned_into_an_empty_answer(
    warehouses: Callable[..., Warehouse],
) -> None:
    writer = scripted({"sql": "SELECT status FROM orders LIMIT 5"}, name="sql")

    async def broken(query: SqlQuery) -> Mapping[str, Any]:
        raise sqlite3.OperationalError("database is locked")

    source = SqlProvider("warehouse", broken)
    async with running(writer.provider, source) as ctx:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            await ask_database(ctx, "x", model=writer.provider, source=source, policy=POLICY)


@pytest.mark.parametrize(
    ("question", "maximum_rows", "message"),
    [(" ", 10, "question: must be a non-empty string"), ("q", 0, "maximum_rows: must be at least")],
)
async def test_bad_arguments_are_refused_before_the_model_is_asked(
    warehouses: Callable[..., Warehouse], question: str, maximum_rows: int, message: str
) -> None:
    writer = scripted({"sql": PAID}, name="sql")
    source = warehouses().provider()
    async with running(writer.provider, source) as ctx:
        with pytest.raises(ValueError, match=message):
            await ask_database(
                ctx,
                question,
                model=writer.provider,
                source=source,
                policy=POLICY,
                maximum_rows=maximum_rows,
            )
    assert writer.calls == 0
