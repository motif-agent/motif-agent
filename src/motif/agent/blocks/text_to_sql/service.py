from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from typing import Any

try:
    from sqlglot import exp
    from sqlglot.dialects.dialect import Dialect
    from sqlglot.dialects.tsql import TSQL
    from sqlglot.errors import SqlglotError
except ModuleNotFoundError as error:
    if error.name != "sqlglot":
        raise
    raise ModuleNotFoundError(
        "blocks/text_to_sql/service.py: sqlglot: package is not installed; "
        "install the optional dependency with: pip install 'motif-agent[sql]'",
        name="sqlglot",
    ) from error

from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from motif.agent.sdk import Context, SdkError

SQL_FIELD = "sql"
SQL_PROMPT = (
    "Write one read-only SQL SELECT statement in the dialect from the settings that answers the "
    "question. Use only the tables and columns of the schema in the settings, add a LIMIT, and "
    "write no comments."
)
SQL_SCHEMA = object_schema({SQL_FIELD: {"type": "string", "minLength": 1}}, [SQL_FIELD])
SQL_MISSING = "sql_missing"
NOT_PARSABLE = "not_parsable"
MULTIPLE_STATEMENTS = "multiple_statements"
NOT_A_SELECT = "not_a_select"
TABLE_NOT_ALLOWED = "table_not_allowed"
COLUMN_NOT_ALLOWED = "column_not_allowed"
LIMIT_MISSING_OR_TOO_LARGE = "limit_missing_or_too_large"
COMMENT_NOT_ALLOWED = "comment_not_allowed"
FUNCTION_NOT_ALLOWED = "function_not_allowed"
WITH_KEY = "with_"
FROM_KEY = "from_"
JOINS_KEY = "joins"
LATERALS_KEY = "laterals"
LIMIT_KEY = "limit"
LIMIT_OPTIONS_KEY = "limit_options"
PERCENT_KEY = "percent"
WITH_TIES_KEY = "with_ties"
LIMIT_EXPRESSIONS_KEY = "expressions"
LIMIT_COUNT_KEY = "expression"
FETCH_COUNT_KEY = "count"
RECURSIVE_KEY = "recursive"
ALIAS_KEY = "alias"
USING_KEY = "using"
TEMPORARY_KEY = "temporary"
CATALOG_KEY = "catalog"
DB_KEY = "db"
NAME_KEY = "this"
TABLE_NAME_KEYS = (CATALOG_KEY, DB_KEY, NAME_KEY)
REPORTING_ORDER = (
    MULTIPLE_STATEMENTS,
    NOT_A_SELECT,
    TABLE_NOT_ALLOWED,
    COLUMN_NOT_ALLOWED,
    FUNCTION_NOT_ALLOWED,
    LIMIT_MISSING_OR_TOO_LARGE,
    COMMENT_NOT_ALLOWED,
)
READ_ONLY_QUERY_PARTS = frozenset(
    {
        "this",
        "expression",
        "expressions",
        "alias",
        "distinct",
        "by_name",
        "side",
        "kind",
        "on",
        WITH_KEY,
        FROM_KEY,
        JOINS_KEY,
        LATERALS_KEY,
        "pivots",
        "sample",
        "where",
        "prewhere",
        "connect",
        "match",
        "group",
        "having",
        "qualify",
        "windows",
        "order",
        "sort",
        "cluster",
        "distribute",
        LIMIT_KEY,
        "offset",
        "exclude",
        "hint",
        "options",
        "operation_modifiers",
        "for_",
    }
)
WRITING_NODES = (
    exp.DML,
    exp.DDL,
    exp.Command,
    exp.Into,
    exp.Lock,
    exp.Drop,
    exp.Alter,
    exp.TruncateTable,
    exp.Set,
    exp.Pragma,
    exp.Use,
    exp.Grant,
    exp.Revoke,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Kill,
    exp.Execute,
    exp.PropertyEQ,
)
ROW_SOURCES = (exp.Table, exp.Subquery, exp.Values, exp.Unnest, exp.Lateral)
LATERAL_ROW_SOURCES = (exp.Subquery, exp.Unnest, exp.Explode)
POSITIONAL_COLUMNS = (exp.Star, exp.Columns, exp.PositionalColumn, exp.Parameter)
STATEMENT_WORDS = frozenset(
    {
        "ALTER",
        "BACKUP",
        "BEGIN",
        "CALL",
        "CHECKPOINT",
        "COMMIT",
        "CREATE",
        "DBCC",
        "DECLARE",
        "DELETE",
        "DENY",
        "DROP",
        "EXEC",
        "EXECUTE",
        "GO",
        "GRANT",
        "INSERT",
        "KILL",
        "MERGE",
        "RECONFIGURE",
        "RESTORE",
        "REVOKE",
        "ROLLBACK",
        "SET",
        "SHUTDOWN",
        "TRUNCATE",
        "UPDATE",
        "USE",
        "WAITFOR",
    }
)


SAFE_FUNCTION_NAMES = (
    "Abs",
    "Avg",
    "Case",
    "Cast",
    "Ceil",
    "Coalesce",
    "Concat",
    "ConcatWs",
    "Count",
    "CountIf",
    "CumeDist",
    "CurrentDate",
    "CurrentTime",
    "CurrentTimestamp",
    "Date",
    "DateAdd",
    "DateDiff",
    "DateSub",
    "DateTrunc",
    "DenseRank",
    "Exists",
    "Extract",
    "FirstValue",
    "Floor",
    "Greatest",
    "GroupConcat",
    "If",
    "Initcap",
    "Lag",
    "LastValue",
    "Lead",
    "Least",
    "Left",
    "Length",
    "Lower",
    "Max",
    "Min",
    "NthValue",
    "Ntile",
    "Nullif",
    "PercentRank",
    "Rank",
    "Right",
    "Round",
    "RowNumber",
    "Sign",
    "Sqrt",
    "Stddev",
    "StddevPop",
    "StddevSamp",
    "StrPosition",
    "Substring",
    "Sum",
    "TimeStrToTime",
    "TimeToStr",
    "TimestampTrunc",
    "ToChar",
    "Trim",
    "TryCast",
    "TsOrDsToTimestamp",
    "Upper",
    "Variance",
    "VariancePop",
)
SAFE_FUNCTIONS: tuple[type[exp.Func], ...] = tuple(
    found
    for name in SAFE_FUNCTION_NAMES
    if isinstance(found := getattr(exp, name, None), type) and issubclass(found, exp.Func)
)

OPERATOR_FUNCTIONS: tuple[type[exp.Expr], ...] = (exp.Connector, exp.Binary)
ALWAYS_ALLOWED_FUNCTIONS = OPERATOR_FUNCTIONS + SAFE_FUNCTIONS


TSQL_STATEMENT_WORDS = STATEMENT_WORDS | frozenset(
    {
        "BREAK",
        "BULK",
        "CLOSE",
        "CONTINUE",
        "DEALLOCATE",
        "DISABLE",
        "DUMP",
        "ENABLE",
        "END",
        "FETCH",
        "GET",
        "GOTO",
        "IF",
        "LINENO",
        "LOAD",
        "MOVE",
        "OPEN",
        "OPENXML",
        "PRINT",
        "RAISERROR",
        "READTEXT",
        "RECEIVE",
        "RETURN",
        "REVERT",
        "SAVE",
        "SEND",
        "SETUSER",
        "THROW",
        "UPDATETEXT",
        "WHILE",
        "WRITETEXT",
    }
)


class SqlInvalid(SdkError):
    def __init__(
        self, violations: tuple[str, ...], *, module: str = "blocks/text_to_sql/service.py"
    ) -> None:
        super().__init__(f"{module}: sql: {', '.join(violations)}")
        self.violations = violations


@dataclass(frozen=True)
class SqlPolicy:
    tables: frozenset[str]
    _: KW_ONLY
    dialect: str
    columns: Mapping[str, frozenset[str]] | None = None
    maximum_limit: int | None = None
    functions: frozenset[str] = frozenset()

    allowed_tables: frozenset[str] = field(init=False, repr=False, compare=False)
    column_restrictions: Mapping[str, frozenset[str]] | None = field(
        init=False, repr=False, compare=False
    )
    resolved_dialect: Dialect = field(init=False, repr=False, compare=False)
    allowed_functions: frozenset[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.dialect, str) or not self.dialect:
            raise ValueError(
                "blocks/text_to_sql/service.py: dialect: name the database's dialect, "
                "for example 'postgres'"
            )
        try:
            resolved = Dialect.get_or_raise(self.dialect)
        except ValueError as error:
            raise ValueError(
                "blocks/text_to_sql/service.py: dialect: is not a dialect sqlglot knows"
            ) from error
        if self.maximum_limit is not None and self.maximum_limit < 0:
            raise ValueError("blocks/text_to_sql/service.py: maximum_limit: must not be negative")
        allowed = frozenset(name.lower() for name in self.tables)
        if not {name.lower() for name in self.columns or {}} <= allowed:
            raise ValueError(
                "blocks/text_to_sql/service.py: columns: name a table that is not allowed"
            )
        restrictions = (
            None
            if self.columns is None
            else {
                table.lower(): frozenset(column.lower() for column in columns)
                for table, columns in self.columns.items()
            }
        )
        object.__setattr__(self, "allowed_tables", allowed)
        object.__setattr__(self, "column_restrictions", restrictions)
        object.__setattr__(self, "resolved_dialect", resolved)
        object.__setattr__(
            self, "allowed_functions", frozenset(name.lower() for name in self.functions)
        )


@dataclass(frozen=True)
class Source:
    names: frozenset[str]
    permitted: frozenset[str] | None


type Restrictions = Mapping[str, frozenset[str]]


def present_parts(node: exp.Expr) -> set[str]:
    return {
        key
        for key, value in node.args.items()
        if value is not None and value is not False and value != []
    }


def writes_or_hides_a_statement(
    node: exp.Expr, statement_words: frozenset[str] = STATEMENT_WORDS
) -> bool:
    if isinstance(node, exp.CTE):
        return not isinstance(node.this, exp.Query)
    if isinstance(node, exp.Query):
        return not present_parts(node) <= READ_ONLY_QUERY_PARTS
    if isinstance(node, exp.Identifier):
        return not node.quoted and node.name.upper() in statement_words
    if isinstance(node, exp.SessionParameter):
        return True
    if isinstance(node, exp.Parameter) and isinstance(node.this, exp.Parameter):
        return True
    return isinstance(node, WRITING_NODES)


def reads_only(statement: exp.Expr, statement_words: frozenset[str] = STATEMENT_WORDS) -> bool:
    outermost = statement
    while isinstance(outermost, exp.Subquery):
        outermost = outermost.this
    if not isinstance(outermost, exp.Select | exp.SetOperation):
        return False
    return not any(writes_or_hides_a_statement(node, statement_words) for node in statement.walk())


def function_names(node: exp.Func) -> frozenset[str]:
    if isinstance(node, exp.Anonymous):
        return frozenset({node.name.lower()})
    return frozenset(name.lower() for name in type(node).sql_names())


def calls_only_allowed_functions(statement: exp.Expr, allowed: frozenset[str]) -> bool:
    for node in statement.find_all(exp.Func):
        if isinstance(node.parent, exp.Dot):
            return False
        if isinstance(node, ALWAYS_ALLOWED_FUNCTIONS):
            continue
        if not function_names(node) & allowed:
            return False
    return True


def qualified_name(table: exp.Table) -> str | None:
    parts = [table.args.get(key) for key in TABLE_NAME_KEYS]
    if parts[-1] is None:
        return None
    named = [part for part in parts if part is not None]
    if any(not isinstance(part, exp.Identifier) or part.args.get(TEMPORARY_KEY) for part in named):
        return None
    return ".".join(part.name.lower() for part in named)


def common_tables_in_reach(node: exp.Expr) -> Iterator[exp.Expr]:
    inner = node
    while (outer := inner.parent) is not None:
        if isinstance(outer, exp.With):
            position = next(
                index for index, declared in enumerate(outer.expressions) if declared is inner
            )
            reach = position + 1 if outer.args.get(RECURSIVE_KEY) else position
            yield from outer.expressions[:reach]
        else:
            declared = outer.args.get(WITH_KEY)
            if declared is not None and declared is not inner:
                yield from declared.expressions
        inner = outer


def names_a_common_table(table: exp.Table) -> bool:
    name = table.this
    if (
        not isinstance(name, exp.Identifier)
        or table.args.get(DB_KEY)
        or table.args.get(CATALOG_KEY)
    ):
        return False
    return any(
        common.args[ALIAS_KEY].this.name == name.name
        and bool(common.args[ALIAS_KEY].this.quoted) == bool(name.quoted)
        for common in common_tables_in_reach(table)
    )


def reads_only_allowed_tables(statement: exp.Expr, allowed: frozenset[str]) -> bool:
    return (
        all(
            names_a_common_table(table) or qualified_name(table) in allowed
            for table in statement.find_all(exp.Table)
        )
        and all(
            isinstance(holder.this, ROW_SOURCES)
            for holder in statement.find_all(exp.From, exp.Join)
        )
        and all(
            isinstance(lateral.this, LATERAL_ROW_SOURCES)
            for lateral in statement.find_all(exp.Lateral)
        )
    )


def alias_of(node: exp.Expr) -> frozenset[str]:
    return frozenset({node.alias.lower()} - {""})


def source_of(node: exp.Expr, restrictions: Restrictions) -> Source | None:
    if isinstance(node, exp.Table):
        name = qualified_name(node)
        if name is None:
            return Source(alias_of(node), None)
        if names_a_common_table(node):
            return Source(alias_of(node) or frozenset({name}), None)
        permitted = restrictions.get(name)
        if permitted is not None and node.alias_column_names:
            permitted = frozenset()
        return Source(alias_of(node) or frozenset({name, name.rsplit(".", 1)[-1]}), permitted)
    if isinstance(node, exp.DerivedTable) and not isinstance(node.this, exp.Table):
        return Source(alias_of(node), None)
    return None


def joined_sources(select: exp.Select, restrictions: Restrictions) -> list[Source]:
    roots = [
        select.args.get(FROM_KEY),
        *(select.args.get(JOINS_KEY) or []),
        *(select.args.get(LATERALS_KEY) or []),
    ]
    found = [
        source_of(node, restrictions)
        for root in roots
        if root is not None
        for node in root.walk(prune=lambda node: isinstance(node, exp.Select | exp.SetOperation))
    ]
    return [source for source in found if source is not None]


def enclosing_selects(node: exp.Expr) -> Iterator[exp.Select]:
    inner = node
    while (outer := inner.parent) is not None:
        if isinstance(outer, exp.CTE):
            return
        if (
            isinstance(inner, exp.Subquery)
            and isinstance(inner.this, exp.Query)
            and inner.arg_key == "this"
            and isinstance(outer, exp.From | exp.Join)
        ):
            return
        if isinstance(outer, exp.Select):
            yield outer
        inner = outer


def names_an_output(column: exp.Column) -> bool:
    ordered = column.parent
    order = ordered.parent if isinstance(ordered, exp.Ordered) else None
    query = order.parent if isinstance(order, exp.Order) else None
    if not isinstance(query, exp.Select | exp.SetOperation):
        return False
    return column.name.lower() in {name.lower() for name in query.named_selects}


def column_is_permitted(column: exp.Column, restrictions: Restrictions) -> bool:
    in_view = [joined_sources(select, restrictions) for select in enclosing_selects(column)]
    sources = [source for joined in in_view for source in joined]
    name = column.name.lower()
    qualifier = ".".join(part.name.lower() for part in column.parts[:-1])
    if qualifier:
        owners = [source for source in sources if qualifier in source.names]
        return bool(owners) and all(
            owner.permitted is None or name in owner.permitted for owner in owners
        )
    if names_an_output(column):
        return True
    if not in_view:
        return False
    restricted = [source.permitted for source in sources if source.permitted is not None]
    if not restricted:
        return True
    return len(in_view[0]) <= 1 and all(name in permitted for permitted in restricted)


def nearest_select_is_unrestricted(node: exp.Expr, restrictions: Restrictions) -> bool:
    nearest = next(enclosing_selects(node), None)
    return nearest is not None and all(
        source.permitted is None for source in joined_sources(nearest, restrictions)
    )


def reads_only_permitted_columns(statement: exp.Expr, restrictions: Restrictions) -> bool:
    for column in statement.find_all(exp.Column):
        if not column_is_permitted(column, restrictions):
            return False
    for positional in statement.find_all(*POSITIONAL_COLUMNS):
        if isinstance(positional.parent, exp.Count | exp.Column):
            continue
        if not nearest_select_is_unrestricted(positional, restrictions):
            return False
    for join in statement.find_all(exp.Join):
        implicit = join.args.get(USING_KEY) or join.method == "NATURAL"
        if implicit and not nearest_select_is_unrestricted(join, restrictions):
            return False
    return True


def row_cap(statement: exp.Expr) -> int | None:
    limit = statement.args.get(LIMIT_KEY)
    if limit is None and isinstance(statement, exp.Subquery):
        return row_cap(statement.this)
    if not isinstance(limit, exp.Limit | exp.Fetch):
        return None
    options = limit.args.get(LIMIT_OPTIONS_KEY)
    if options is not None and (options.args.get(PERCENT_KEY) or options.args.get(WITH_TIES_KEY)):
        return None
    if limit.args.get(LIMIT_EXPRESSIONS_KEY):
        return None
    count = limit.args.get(FETCH_COUNT_KEY if isinstance(limit, exp.Fetch) else LIMIT_COUNT_KEY)
    if not isinstance(count, exp.Literal) or count.is_string:
        return None
    digits = str(count.this)
    return int(digits) if digits.isascii() and digits.isdigit() else None


def statement_violations(statement: exp.Expr, policy: SqlPolicy) -> set[str]:
    found: set[str] = set()
    words = TSQL_STATEMENT_WORDS if isinstance(policy.resolved_dialect, TSQL) else STATEMENT_WORDS
    if not reads_only(statement, words):
        found.add(NOT_A_SELECT)
    if not reads_only_allowed_tables(statement, policy.allowed_tables):
        found.add(TABLE_NOT_ALLOWED)
    if policy.column_restrictions is not None:
        if not reads_only_permitted_columns(statement, policy.column_restrictions):
            found.add(COLUMN_NOT_ALLOWED)
    if not calls_only_allowed_functions(statement, policy.allowed_functions):
        found.add(FUNCTION_NOT_ALLOWED)
    if policy.maximum_limit is not None:
        cap = row_cap(statement)
        if cap is None or cap > policy.maximum_limit:
            found.add(LIMIT_MISSING_OR_TOO_LARGE)
    return found


def violations(sql: str, policy: SqlPolicy) -> tuple[str, ...]:
    dialect = policy.resolved_dialect
    try:
        tokens = dialect.tokenize(sql)
        parsed = dialect.parser().parse(tokens, sql)
    except (SqlglotError, RecursionError, ValueError, IndexError, TypeError):
        return (NOT_PARSABLE,)
    statements = [
        statement
        for statement in parsed
        if statement is not None and not isinstance(statement, exp.Semicolon)
    ]
    if not statements:
        return (NOT_PARSABLE,)
    found = (
        {MULTIPLE_STATEMENTS}
        if len(statements) > 1
        else statement_violations(statements[0], policy)
    )
    if any(token.comments for token in tokens):
        found.add(COMMENT_NOT_ALLOWED)
    return tuple(code for code in REPORTING_ORDER if code in found)


def schema_of_policy(policy: SqlPolicy) -> dict[str, list[str] | None]:
    columns = policy.columns or {}
    return {
        table: None if table not in columns else sorted(columns[table])
        for table in sorted(policy.tables)
    }


def permitted_sql(response: Mapping[str, Any], policy: SqlPolicy) -> str:
    sql = response.get(SQL_FIELD)
    if not isinstance(sql, str):
        raise SqlInvalid((SQL_MISSING,))
    found = violations(sql, policy)
    if found:
        raise SqlInvalid(found)
    return sql


async def sql_by_model(
    ctx: Context,
    model: ModelProvider,
    question: str,
    prompt: str,
    policy: SqlPolicy,
    schema: Mapping[str, Any],
    *,
    attempts: int,
) -> str:
    request = ModelRequest(
        prompt or SQL_PROMPT,
        question,
        {"schema": schema, "dialect": policy.dialect},
        SQL_SCHEMA,
    )
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: permitted_sql(response, policy),
        (SqlInvalid,),
        attempts,
    )
