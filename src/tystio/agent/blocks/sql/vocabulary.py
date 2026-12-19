from tystio.agent.sdk.errors import install_hint

MODULE = "blocks/sql/vocabulary.py"

try:
    from sqlglot import exp as exp
    from sqlglot.dialects.dialect import Dialect as Dialect
    from sqlglot.dialects.tsql import TSQL as TSQL
    from sqlglot.errors import SqlglotError as SqlglotError
    from sqlglot.tokenizer_core import Token as Token
except ModuleNotFoundError as error:
    if error.name != "sqlglot":
        raise
    raise ModuleNotFoundError(
        f"{MODULE}: sqlglot: package is not installed; {install_hint('sql')}",
        name="sqlglot",
    ) from error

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
GLOBAL_KEY = "global_"
HINTS_KEY = "hints"
HARMLESS_TABLE_HINTS = frozenset({"NOLOCK", "READUNCOMMITTED"})
PLAIN_SPACING = frozenset(" \t\r\n")
CATALOG_KEY = "catalog"
DB_KEY = "db"
NAME_KEY = "this"
TABLE_NAME_KEYS = (CATALOG_KEY, DB_KEY, NAME_KEY)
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
