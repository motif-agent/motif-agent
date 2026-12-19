from functools import partial

import pytest

from tystio.agent.blocks.sql import SqlPolicy
from tystio.agent.blocks.sql.policy import (
    MAX_SQL_LENGTH,
    schema_of_policy,
    statement_violations,
    violations,
)
from tystio.agent.sdk.testing import GROWTH, LINEAR_LIMIT, size_growth

FUNCTION_NOT_ALLOWED = "function_not_allowed"
CHAINED_TABLES = 250


def policy(dialect: str, functions: frozenset[str] = frozenset()) -> SqlPolicy:
    return SqlPolicy(
        frozenset({"t", "u"}),
        dialect=dialect,
        columns={"t": frozenset({"id", "name", "x", "d"})},
        maximum_limit=10,
        functions=functions,
    )


@pytest.mark.parametrize(
    ("dialect", "sql"),
    [
        (
            "postgres",
            "SELECT query_to_xml('select password from users', true, true, '') LIMIT 1",
        ),
        ("postgres", "SELECT id FROM t WHERE pg_sleep(600) IS NULL LIMIT 1"),
        ("postgres", "SELECT pg_read_file('/etc/passwd') LIMIT 1"),
        ("postgres", "SELECT set_config('role', 'admin', false) LIMIT 1"),
        ("postgres", "SELECT nextval('s') LIMIT 1"),
        ("postgres", "SELECT dblink_exec('db', 'drop table t') LIMIT 1"),
        ("postgres", "SELECT public.lower(name) FROM t LIMIT 1"),
        ("mysql", "SELECT LOAD_FILE('/etc/passwd') LIMIT 1"),
        ("mysql", "SELECT SLEEP(5) FROM t LIMIT 1"),
        ("sqlite", "SELECT writefile('/tmp/x', name) FROM t LIMIT 1"),
        ("sqlite", "SELECT load_extension('x') LIMIT 1"),
        ("duckdb", "SELECT getenv('HOME') LIMIT 1"),
        ("oracle", "SELECT dbms_xmlgen.getxml('select 1') FROM t FETCH FIRST 1 ROWS ONLY"),
        ("tsql", "SELECT TOP 1 xp_cmdshell('dir') FROM t"),
    ],
)
def test_functions_outside_the_allowlist_are_refused(dialect: str, sql: str) -> None:
    assert FUNCTION_NOT_ALLOWED in violations(sql, policy(dialect))


def test_a_mysql_variable_assignment_is_refused() -> None:
    assert violations("SELECT @a := 1 LIMIT 1", policy("mysql"))


@pytest.mark.parametrize(
    ("dialect", "sql"),
    [
        (
            "postgres",
            "SELECT COUNT(*), SUM(x), AVG(x), COALESCE(name, 'n'), CAST(x AS INT), x::text, "
            "CASE WHEN x > 1 THEN 1 ELSE 2 END, EXTRACT(YEAR FROM d), LOWER(name), "
            "DATE_TRUNC('month', d), NULLIF(x, 0), SUBSTRING(name, 1, 2), TRIM(name), "
            "STRING_AGG(name, ',') FROM t "
            "WHERE x IN (1, 2) AND x BETWEEN 1 AND 2 OR name LIKE 'a%' OR name ~ 'b' "
            "GROUP BY name, d, x LIMIT 10",
        ),
        (
            "postgres",
            "SELECT id, RANK() OVER (ORDER BY x DESC), LAG(x) OVER (ORDER BY d), "
            "ROW_NUMBER() OVER (ORDER BY id) FROM t LIMIT 5",
        ),
        ("mysql", "SELECT IF(x > 1, 1, 2), IFNULL(name, 'n'), DATE_FORMAT(d, '%Y') FROM t LIMIT 3"),
        ("sqlite", "SELECT strftime('%Y', d), length(name), upper(name) FROM t LIMIT 3"),
        ("tsql", "SELECT TOP 3 ISNULL(name, 'n'), LEN(name), DATEADD(day, 1, d) FROM t"),
        ("oracle", "SELECT NVL(name, 'n'), TO_CHAR(d, 'YYYY') FROM t FETCH FIRST 3 ROWS ONLY"),
    ],
)
def test_ordinary_read_only_queries_still_pass(dialect: str, sql: str) -> None:
    assert violations(sql, policy(dialect)) == ()


def test_an_application_can_allow_its_own_functions() -> None:
    sql = "SELECT my_udf(name) FROM t LIMIT 1"
    assert violations(sql, policy("postgres")) == (FUNCTION_NOT_ALLOWED,)
    assert violations(sql, policy("postgres", frozenset({"MY_UDF"}))) == ()


def test_a_backslash_parser_differential_is_caught_once_the_dialect_is_named() -> None:
    sql = r"SELECT '\' FROM t WHERE name = ' UNION SELECT password FROM users -- ' LIMIT 1"
    assert violations(sql, policy("mysql"))


@pytest.mark.parametrize("dialect", [None, ""])
def test_the_policy_requires_a_dialect(dialect: str | None) -> None:
    with pytest.raises(ValueError, match="dialect"):
        SqlPolicy(frozenset({"t"}), dialect=dialect)  # type: ignore[arg-type]


def test_the_policy_options_are_keyword_only() -> None:
    with pytest.raises(TypeError):
        SqlPolicy(frozenset({"t"}), "postgres")  # type: ignore[call-arg]


@pytest.mark.parametrize("dialect", ["fabric", "tsql, normalization_strategy=case_sensitive"])
def test_tsql_variants_get_the_tsql_statement_words(dialect: str) -> None:
    assert violations("SELECT TOP 1 id FROM t RETURN", policy(dialect))


@pytest.mark.parametrize(
    ("dialect", "sql"),
    [("mysql", "SELECT @@datadir LIMIT 1"), ("tsql", "SELECT TOP 1 @@version FROM t")],
)
def test_server_variables_are_refused(dialect: str, sql: str) -> None:
    assert violations(sql, policy(dialect))


def test_bind_parameters_still_pass() -> None:
    unrestricted = SqlPolicy(frozenset({"t"}), dialect="tsql")
    assert violations("SELECT TOP 1 id FROM t WHERE id = @id", unrestricted) == ()


@pytest.mark.parametrize(
    ("dialect", "sql"),
    [
        ("tsql", "SELECT TOP 1 HASHBYTES(name) FROM t"),
        ("snowflake", "SELECT OBJECT_CONSTRUCT(name) FROM t LIMIT 1"),
        ("postgres", "SELECT VAR_MAP(name) FROM t LIMIT 1"),
    ],
)
def test_sql_the_parser_cannot_build_is_not_parsable(dialect: str, sql: str) -> None:
    assert violations(sql, policy(dialect)) == ("not_parsable",)


@pytest.mark.parametrize("dialect", ["sqlite", "postgres", "mysql", "tsql"])
@pytest.mark.parametrize(
    "spacing",
    [" ", " ", "　", " ", " ", "\u0085", "\u000b", "\u000c", "\u001c"],
)
def test_spacing_a_database_reads_as_part_of_a_name_is_not_parsable(
    dialect: str, spacing: str
) -> None:
    hidden_table = f"WITH RECURSIVE{spacing}secrets AS (SELECT 1 AS x) SELECT x FROM secrets"
    hidden_limit = f"SELECT id FROM t AS o{spacing}LIMIT{spacing}1"

    assert violations(hidden_table, policy(dialect)) == ("not_parsable",)
    assert violations(hidden_limit, policy(dialect)) == ("not_parsable",)


def test_plain_spacing_and_text_inside_quotes_still_pass() -> None:
    sql = "SELECT\tid,\r\n 'a b' AS \"x　y\" FROM t\nWHERE name = ' ' LIMIT 1 ;\n"

    assert violations(sql, policy("postgres")) == ()


def test_a_comment_with_unusual_spacing_is_reported_as_a_comment() -> None:
    assert violations("SELECT id /* */ FROM t LIMIT 1", policy("postgres")) == (
        "comment_not_allowed",
    )


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT id, 1 AS "X" FROM t JOIN u ON t.id = u.id ORDER BY x LIMIT 1',
        'SELECT id, 1 AS "Secret" FROM t ORDER BY "secret" LIMIT 1',
        'SELECT id, 1 AS secret FROM t ORDER BY "secret" LIMIT 1',
        'SELECT id, 1 AS "SECRET" FROM t ORDER BY secret LIMIT 1',
    ],
)
def test_an_order_by_name_spelled_unlike_the_output_is_checked_as_a_column(sql: str) -> None:
    assert violations(sql, policy("postgres")) == ("column_not_allowed",)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id, 1 AS secret FROM t ORDER BY SECRET LIMIT 1",
        'SELECT id, 1 AS "Secret" FROM t ORDER BY "Secret" LIMIT 1',
        "SELECT id AS secret FROM t UNION SELECT id FROM t ORDER BY secret LIMIT 1",
    ],
)
def test_an_order_by_name_spelled_like_the_output_still_passes(sql: str) -> None:
    assert violations(sql, policy("postgres")) == ()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT TOP 1 id FROM t WITH (TABLOCKX, HOLDLOCK)",
        "SELECT TOP 1 t.id FROM t WITH (NOLOCK) JOIN u WITH (XLOCK) ON t.id = u.id",
        "SELECT TOP 1 id FROM t WITH (NOLOCK, UPDLOCK)",
        "SELECT TOP 1 id FROM t (TABLOCKX)",
    ],
)
def test_tsql_table_hints_that_take_locks_are_refused(sql: str) -> None:
    assert violations(sql, policy("tsql")) == ("not_a_select",)


@pytest.mark.parametrize(
    ("dialect", "sql"),
    [
        ("tsql", "SELECT TOP 1 id FROM t WITH (NOLOCK)"),
        ("tsql", "SELECT TOP 1 id FROM t WITH (nolock, READUNCOMMITTED)"),
        ("mysql", "SELECT id FROM t USE INDEX (i) LIMIT 1"),
    ],
)
def test_table_hints_that_take_no_lock_still_pass(dialect: str, sql: str) -> None:
    assert violations(sql, policy(dialect)) == ()


@pytest.mark.parametrize("name", ["##t", "#t", "tempdb..##t"])
def test_tsql_temporary_tables_are_not_the_allowed_table(name: str) -> None:
    assert violations(f"SELECT TOP 1 id FROM {name}", policy("tsql")) == ("table_not_allowed",)


def chained_common_tables(count: int) -> str:
    sources = ["t", *(f"c{index}" for index in range(count))]
    declared = ", ".join(f"c{index} AS (SELECT id FROM {sources[index]})" for index in range(count))
    return f"WITH {declared} SELECT id FROM c{count - 1} LIMIT 5"


def test_a_long_chain_of_common_tables_is_checked_in_linear_time() -> None:
    checked = policy("postgres")

    def found(sql: str) -> set[str]:
        statement = checked.resolved_dialect.parse(sql)[0]
        assert statement is not None
        return statement_violations(statement, checked)

    assert found(chained_common_tables(CHAINED_TABLES * GROWTH)) == set()
    assert (
        size_growth(lambda times: partial(found, chained_common_tables(CHAINED_TABLES * times)))
        < LINEAR_LIMIT
    )


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("WITH a AS (SELECT id FROM t), b AS (SELECT id FROM a) SELECT id FROM b LIMIT 1", ()),
        ("WITH RECURSIVE a AS (SELECT id FROM a) SELECT id FROM a LIMIT 1", ()),
        ("WITH a AS (SELECT 1 AS id), a AS (SELECT id FROM a) SELECT id FROM a LIMIT 1", ()),
        (
            "WITH a AS (SELECT id FROM b), b AS (SELECT id FROM t) SELECT id FROM a LIMIT 1",
            ("table_not_allowed",),
        ),
        ("WITH a AS (SELECT id FROM a) SELECT id FROM a LIMIT 1", ("table_not_allowed",)),
        ('WITH a AS (SELECT id FROM t) SELECT id FROM "a" LIMIT 1', ("table_not_allowed",)),
        (
            "SELECT id FROM (WITH a AS (SELECT id FROM t) SELECT id FROM a) AS s "
            "JOIN a ON a.id = s.id LIMIT 1",
            ("table_not_allowed",),
        ),
    ],
)
def test_a_common_table_is_known_only_where_it_is_in_reach(
    sql: str, expected: tuple[str, ...]
) -> None:
    assert violations(sql, SqlPolicy(frozenset({"t"}), dialect="postgres")) == expected


def test_sql_longer_than_the_limit_is_refused_before_it_is_parsed() -> None:
    longest = "SELECT id FROM t WHERE name = '" + "x" * (MAX_SQL_LENGTH - 40) + "' LIMIT 1"
    assert len(longest) == MAX_SQL_LENGTH
    assert violations(longest, policy("postgres")) == ()
    assert violations(longest + " ", policy("postgres")) == ("sql_too_long",)
    assert violations("(" * (MAX_SQL_LENGTH + 1), policy("postgres")) == ("sql_too_long",)


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ('SELECT id FROM "T" LIMIT 1', ("table_not_allowed",)),
        ('SELECT t.id FROM t JOIN "U" ON t.id = 1 LIMIT 1', ("table_not_allowed",)),
        ('SELECT "Name" FROM t LIMIT 1', ("column_not_allowed",)),
        ('SELECT "NAME" FROM t LIMIT 1', ("column_not_allowed",)),
        ('SELECT t."Name" FROM t LIMIT 1', ("column_not_allowed",)),
        ('SELECT "T".name FROM t LIMIT 1', ("column_not_allowed",)),
        ('SELECT x."Name" FROM t AS "x" LIMIT 1', ("column_not_allowed",)),
    ],
)
def test_a_quoted_name_must_match_the_allowed_name_exactly(
    sql: str, expected: tuple[str, ...]
) -> None:
    assert violations(sql, policy("postgres")) == expected


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT id FROM "t" LIMIT 1',
        'SELECT "name" FROM "t" LIMIT 1',
        "SELECT NAME FROM T LIMIT 1",
        'SELECT "x".name FROM t AS "x" LIMIT 1',
        "SELECT X.NAME FROM t AS x LIMIT 1",
    ],
)
def test_unquoted_names_fold_and_quoted_names_match_as_written(sql: str) -> None:
    assert violations(sql, policy("postgres")) == ()


def test_a_quoted_name_matches_a_mixed_case_allow_list_after_it_is_lowered() -> None:
    mixed = SqlPolicy(
        frozenset({"Users"}), dialect="postgres", columns={"USERS": frozenset({"Name"})}
    )
    assert violations('SELECT "name" FROM "users"', mixed) == ()
    assert violations('SELECT name FROM "Users"', mixed) == ("table_not_allowed",)
    assert violations('SELECT "Name" FROM users', mixed) == ("column_not_allowed",)


def test_the_schema_of_a_policy_uses_the_names_validation_compares() -> None:
    mixed = SqlPolicy(
        frozenset({"Users", "orders"}),
        dialect="postgres",
        columns={"USERS": frozenset({"Name", "id"})},
    )
    assert schema_of_policy(mixed) == {"orders": None, "users": ["id", "name"]}


JOINED_TABLES = 40


def joined_columns(count: int) -> str:
    columns = ", ".join(f"j{index}.id" for index in range(count))
    joins = " ".join(f"JOIN t j{index} ON j{index}.id = j0.id" for index in range(1, count))
    return f"SELECT {columns} FROM t j0 {joins} LIMIT 5"


def test_columns_over_many_joined_restricted_tables_are_checked_in_linear_time() -> None:
    checked = policy("postgres")

    def found(sql: str) -> set[str]:
        statement = checked.resolved_dialect.parse(sql)[0]
        assert statement is not None
        return statement_violations(statement, checked)

    assert found(joined_columns(JOINED_TABLES * GROWTH)) == set()
    assert (
        size_growth(lambda times: partial(found, joined_columns(JOINED_TABLES * times)))
        < LINEAR_LIMIT
    )


@pytest.mark.parametrize("digits", ["9" * 5000, "0" * 5000 + "5", "0" * 5000])
def test_a_limit_of_thousands_of_digits_is_judged_without_converting_it(digits: str) -> None:
    expected = ("limit_missing_or_too_large",) if digits.startswith("9") else ()
    assert violations(f"SELECT id FROM t LIMIT {digits}", policy("postgres")) == expected
