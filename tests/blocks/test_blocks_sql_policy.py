import pytest

from motif.agent.blocks.sql import SqlPolicy
from motif.agent.blocks.sql.policy import violations

FUNCTION_NOT_ALLOWED = "function_not_allowed"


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
