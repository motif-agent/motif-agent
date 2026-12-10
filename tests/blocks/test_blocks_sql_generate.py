from typing import Any

import pytest

from block_fakes import codes, plain, running, scripted, verified
from motif.agent.blocks import sql
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from motif.agent.blocks.sql import (
    SqlInvalid,
    SqlPolicy,
    SqlPolicyVerifier,
)
from motif.agent.blocks.sql.policy import violations
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import Verdict

POLICY = SqlPolicy(
    frozenset({"orders", "customers", "sales.items"}),
    dialect="postgres",
    columns={"customers": frozenset({"id", "name"})},
    maximum_limit=10,
)
OPEN = SqlPolicy(frozenset({"orders", "customers"}), dialect="postgres")
SCHEMA = {"orders": ["id", "total"], "customers": ["id", "name"]}
GOOD = "SELECT id, total FROM orders ORDER BY total DESC LIMIT 5"


async def test_sql_generate_returns_permitted_sql_and_describes_the_task() -> None:
    model = scripted({"sql": GOOD})
    async with running(model.provider) as ctx:
        written = await sql.generate(
            ctx,
            "top orders",
            model=model.provider,
            prompt="write sql",
            policy=POLICY,
            schema=SCHEMA,
        )
    assert written == GOOD
    assert plain(model.requests) == [
        ModelRequest("write sql", "top orders", {"schema": SCHEMA, "dialect": "postgres"})
    ]


async def test_sql_generate_retries_until_the_sql_is_permitted() -> None:
    model = scripted(
        {"sql": "DELETE FROM orders"},
        {"query": GOOD},
        {"sql": "SELECT password FROM customers LIMIT 1"},
        {"sql": GOOD},
    )
    async with running(model.provider) as ctx:
        written = await sql.generate(
            ctx, "top orders", model=model.provider, prompt="p", policy=POLICY, attempts=4
        )
    assert written == GOOD
    assert model.calls == 4
    assert model.requests[0].parameters == {
        "schema": {"customers": ["id", "name"], "orders": None, "sales.items": None},
        "dialect": "postgres",
    }


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ({"sql": "DELETE FROM orders"}, ("not_a_select", "limit_missing_or_too_large")),
        ({"sql": "SELECT id FROM secrets"}, ("table_not_allowed", "limit_missing_or_too_large")),
        ({"sql": 42}, ("sql_missing",)),
        ({}, ("sql_missing",)),
    ],
)
async def test_sql_generate_raises_the_violations_once_attempts_are_exhausted(
    answer: Any, expected: tuple[str, ...]
) -> None:
    model = scripted(answer)
    async with running(model.provider) as ctx:
        with pytest.raises(SqlInvalid, match="blocks/sql/service.py: sql: ") as raised:
            await sql.generate(
                ctx, "q", model=model.provider, prompt="p", policy=POLICY, attempts=2
            )
    assert raised.value.violations == expected
    assert model.calls == 2


async def test_sql_generate_refuses_bad_attempts_non_objects_and_unregistered_models() -> None:
    model = scripted("SELECT 1")
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match="attempts: must be at least 1"):
            await sql.generate(
                ctx, "q", model=model.provider, prompt="p", policy=POLICY, attempts=0
            )
        with pytest.raises(ModelResponseInvalid, match="must be a JSON object"):
            await sql.generate(ctx, "q", model=model.provider, prompt="p", policy=POLICY)
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await sql.generate(ctx, "q", model=model.provider, prompt="p", policy=POLICY)
    assert model.calls == 1


@pytest.mark.parametrize(
    ("sql", "restricted", "unrestricted"),
    [
        (
            "WITH recent AS (SELECT id FROM orders LIMIT 5) SELECT id FROM recent LIMIT 5",
            (),
            (),
        ),
        (
            "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 3) "
            "SELECT n FROM r LIMIT 3",
            (),
            (),
        ),
        (
            "WITH r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 3) "
            "SELECT n FROM r LIMIT 3",
            ("table_not_allowed",),
            ("table_not_allowed",),
        ),
        (
            "WITH d AS (DELETE FROM orders RETURNING id) SELECT id FROM d LIMIT 1",
            ("not_a_select", "column_not_allowed"),
            ("not_a_select",),
        ),
        ("(SELECT id FROM orders LIMIT 5)", (), ()),
        ("SELECT id FROM orders FETCH FIRST 5 ROWS ONLY", (), ()),
        (
            "SELECT id FROM orders FETCH FIRST 50 PERCENT ROWS ONLY",
            ("limit_missing_or_too_large",),
            (),
        ),
        ("SELECT id FROM orders FETCH FIRST 5 ROWS WITH TIES", ("limit_missing_or_too_large",), ()),
        ("SELECT id FROM orders LIMIT '5'", ("limit_missing_or_too_large",), ()),
        ("SELECT id FROM orders LIMIT 5 + 5", ("limit_missing_or_too_large",), ()),
        ("SELECT id FROM orders LIMIT ALL", ("limit_missing_or_too_large",), ()),
        ("SELECT id FROM orders UNION SELECT id FROM customers LIMIT 5", (), ()),
        ("SELECT o.id, c.name FROM orders o JOIN customers c ON o.id = c.id LIMIT 5", (), ()),
        (
            "SELECT o.id, c.password FROM orders o JOIN customers c ON o.id = c.id LIMIT 5",
            ("column_not_allowed",),
            (),
        ),
        (
            "SELECT name FROM orders JOIN customers ON orders.id = customers.id LIMIT 5",
            ("column_not_allowed",),
            (),
        ),
        ("SELECT c.* FROM customers c LIMIT 5", ("column_not_allowed",), ()),
        ("SELECT c FROM customers c LIMIT 5", ("column_not_allowed",), ()),
        ("SELECT COUNT(*) FROM customers LIMIT 5", (), ()),
        ("SELECT id FROM orders JOIN customers USING (id) LIMIT 5", ("column_not_allowed",), ()),
        ("SELECT id FROM orders NATURAL JOIN customers LIMIT 5", ("column_not_allowed",), ()),
        ("SELECT x.id FROM (SELECT id FROM customers) AS x LIMIT 5", (), ()),
        (
            "SELECT x.password FROM (SELECT password FROM customers) AS x LIMIT 5",
            ("column_not_allowed",),
            (),
        ),
        ("SELECT id FROM customers AS c(a, b) LIMIT 5", ("column_not_allowed",), ()),
        ("SELECT id FROM sales.items LIMIT 5", (), ("table_not_allowed",)),
        ("SELECT id FROM other.items LIMIT 5", ("table_not_allowed",), ("table_not_allowed",)),
        ("SELECT name AS n FROM customers ORDER BY n LIMIT 5", (), ()),
        ("SELECT name FROM customers ORDER BY password LIMIT 5", ("column_not_allowed",), ()),
        ("SELECT id FROM orders, LATERAL (SELECT id FROM customers) AS l LIMIT 5", (), ()),
        (
            "SELECT id FROM generate_series(1, 3) LIMIT 5",
            ("table_not_allowed", "function_not_allowed"),
            ("table_not_allowed", "function_not_allowed"),
        ),
        (
            "SELECT id FROM orders WHERE EXISTS (SELECT 1 FROM secrets) LIMIT 5",
            ("table_not_allowed",),
            ("table_not_allowed",),
        ),
        (
            "SELECT (SELECT password FROM customers LIMIT 1) AS p FROM orders LIMIT 5",
            ("column_not_allowed",),
            (),
        ),
        (
            "SELECT name FROM customers WHERE id = 1 FOR UPDATE LIMIT 5",
            ("not_a_select",),
            ("not_a_select",),
        ),
        (
            "SELECT id INTO newtable FROM orders LIMIT 5",
            ("not_a_select", "table_not_allowed"),
            ("not_a_select", "table_not_allowed"),
        ),
        (
            "SELECT id FROM orders /* hi */ LIMIT 5",
            ("comment_not_allowed",),
            ("comment_not_allowed",),
        ),
        ('SELECT id FROM "orders" LIMIT 5', (), ()),
        ("SELECT * FROM (VALUES (1), (2)) AS v(x) LIMIT 5", (), ()),
        ("SELECT id FROM pg_temp.orders LIMIT 5", ("table_not_allowed",), ("table_not_allowed",)),
        (
            "SELECT md5(name) FROM customers LIMIT 5",
            ("function_not_allowed",),
            ("function_not_allowed",),
        ),
        (";", ("not_parsable",), ("not_parsable",)),
        ("SELECT 1; SELECT 2", ("multiple_statements",), ("multiple_statements",)),
    ],
)
def test_sql_policy_violations(
    sql: str, restricted: tuple[str, ...], unrestricted: tuple[str, ...]
) -> None:
    assert violations(sql, POLICY) == restricted
    assert violations(sql, OPEN) == unrestricted


def test_sql_policy_function_allowlist_is_case_insensitive() -> None:
    policy = SqlPolicy(frozenset({"customers"}), dialect="postgres", functions=frozenset({"MD5"}))
    assert violations("SELECT md5(name) FROM customers", policy) == ()
    assert violations("SELECT sha1(name) FROM customers", policy) == ("function_not_allowed",)


def test_sql_policy_reads_tsql_with_its_own_statement_words() -> None:
    policy = SqlPolicy(frozenset({"t"}), dialect="tsql", maximum_limit=10)
    assert violations("SELECT TOP 5 id FROM t", policy) == ()
    assert violations("SELECT id FROM t", policy) == ("limit_missing_or_too_large",)
    assert violations("SELECT TOP 5 id FROM t PRINT 'x'", policy) != ()


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"dialect": ""}, "dialect: name the database's dialect"),
        ({"dialect": 3}, "dialect: name the database's dialect"),
        ({"dialect": "not-a-dialect"}, "dialect: is not a dialect sqlglot knows"),
        ({"dialect": "postgres", "maximum_limit": -1}, "maximum_limit: must not be negative"),
        (
            {"dialect": "postgres", "columns": {"secrets": frozenset({"value"})}},
            "columns: name a table that is not allowed",
        ),
    ],
)
def test_sql_policy_refuses_inconsistent_configuration(
    arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        SqlPolicy(frozenset({"orders"}), **arguments)


def test_sql_policy_requires_the_dialect_by_keyword() -> None:
    with pytest.raises(TypeError):
        SqlPolicy(frozenset({"orders"}), "postgres")  # type: ignore[call-arg]
    policy = SqlPolicy(frozenset({"Orders"}), dialect="postgres", columns={"ORDERS": {"ID"}})  # type: ignore[dict-item]
    assert policy.allowed_tables == frozenset({"orders"})
    assert policy.column_restrictions == {"orders": frozenset({"id"})}
    assert violations("SELECT id FROM orders", policy) == ()
    assert violations("SELECT total FROM orders", policy) == ("column_not_allowed",)


async def test_sql_policy_verifier_passes_permitted_sql() -> None:
    verifier = SqlPolicyVerifier("blocks.sql", POLICY)
    assert (await verified(verifier, {"sql": GOOD})).verdict is Verdict.PASS
    nested = SqlPolicyVerifier("blocks.sql", POLICY, field="plan.sql", verifier_id="sql-v")
    assert (await verified(nested, {"plan": {"sql": GOOD}})).verdict is Verdict.PASS
    assert nested.verifier_id == "sql-v"


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ({"sql": "DELETE FROM orders LIMIT 1"}, ("not_a_select",)),
        ({"sql": "SELECT id FROM orders"}, ("limit_missing_or_too_large",)),
        ({"sql": "SELECT 1 LIMIT 1; SELECT 2 LIMIT 1"}, ("multiple_statements",)),
        ({"sql": None}, ("sql_missing",)),
        ({"query": GOOD}, ("sql_missing",)),
        (GOOD, ("sql_missing",)),
    ],
)
async def test_sql_policy_verifier_fails_violating_or_missing_sql(
    subject: Any, expected: tuple[str, ...]
) -> None:
    result = await verified(SqlPolicyVerifier("blocks.sql", POLICY), subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == expected
    assert {diagnostic.target for diagnostic in result.diagnostics} == {"sql"}
