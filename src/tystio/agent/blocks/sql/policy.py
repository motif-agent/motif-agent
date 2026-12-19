from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field

from tystio.agent.blocks.common import BlockInvalid
from tystio.agent.blocks.sql.vocabulary import (
    ALIAS_KEY,
    ALWAYS_ALLOWED_FUNCTIONS,
    CATALOG_KEY,
    DB_KEY,
    FETCH_COUNT_KEY,
    FROM_KEY,
    GLOBAL_KEY,
    HARMLESS_TABLE_HINTS,
    HINTS_KEY,
    JOINS_KEY,
    LATERAL_ROW_SOURCES,
    LATERALS_KEY,
    LIMIT_COUNT_KEY,
    LIMIT_EXPRESSIONS_KEY,
    LIMIT_KEY,
    LIMIT_OPTIONS_KEY,
    PERCENT_KEY,
    PLAIN_SPACING,
    POSITIONAL_COLUMNS,
    READ_ONLY_QUERY_PARTS,
    RECURSIVE_KEY,
    ROW_SOURCES,
    STATEMENT_WORDS,
    TABLE_NAME_KEYS,
    TEMPORARY_KEY,
    TSQL,
    TSQL_STATEMENT_WORDS,
    USING_KEY,
    WITH_KEY,
    WITH_TIES_KEY,
    WRITING_NODES,
    Dialect,
    SqlglotError,
    Token,
    exp,
)

MODULE = "blocks/sql/policy.py"

COMMON_TABLES_META = "tystio_common_tables"
MAX_SQL_LENGTH = 32_768

SQL_MISSING = "sql_missing"
SQL_TOO_LONG = "sql_too_long"
NOT_PARSABLE = "not_parsable"
MULTIPLE_STATEMENTS = "multiple_statements"
NOT_A_SELECT = "not_a_select"
TABLE_NOT_ALLOWED = "table_not_allowed"
COLUMN_NOT_ALLOWED = "column_not_allowed"
LIMIT_MISSING_OR_TOO_LARGE = "limit_missing_or_too_large"
COMMENT_NOT_ALLOWED = "comment_not_allowed"
FUNCTION_NOT_ALLOWED = "function_not_allowed"
REPORTING_ORDER = (
    MULTIPLE_STATEMENTS,
    NOT_A_SELECT,
    TABLE_NOT_ALLOWED,
    COLUMN_NOT_ALLOWED,
    FUNCTION_NOT_ALLOWED,
    LIMIT_MISSING_OR_TOO_LARGE,
    COMMENT_NOT_ALLOWED,
)


class SqlInvalid(BlockInvalid):
    def __init__(self, violations: tuple[str, ...], *, module: str = MODULE) -> None:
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
                f"{MODULE}: dialect: name the database's dialect, for example 'postgres'"
            )
        try:
            resolved = Dialect.get_or_raise(self.dialect)
        except ValueError as error:
            raise ValueError(f"{MODULE}: dialect: is not a dialect sqlglot knows") from error
        if self.maximum_limit is not None and self.maximum_limit < 0:
            raise ValueError(f"{MODULE}: maximum_limit: must not be negative")
        allowed = frozenset(name.lower() for name in self.tables)
        if not {name.lower() for name in self.columns or {}} <= allowed:
            raise ValueError(f"{MODULE}: columns: name a table that is not allowed")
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


def writes_or_hides_a_statement(node: exp.Expr, statement_words: frozenset[str]) -> bool:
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


def takes_a_lock(table: exp.Table) -> bool:
    return any(
        isinstance(hint, exp.WithTableHint)
        and not all(
            isinstance(option, exp.Var) and option.name.upper() in HARMLESS_TABLE_HINTS
            for option in hint.expressions
        )
        for hint in table.args.get(HINTS_KEY) or []
    )


def reads_only(statement: exp.Expr, statement_words: frozenset[str]) -> bool:
    outermost = statement
    while isinstance(outermost, exp.Subquery):
        outermost = outermost.this
    if not isinstance(outermost, exp.Select | exp.SetOperation):
        return False
    if any(takes_a_lock(table) for table in statement.find_all(exp.Table)):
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


def folded(name: exp.Expr) -> str:
    """An unquoted name in lower case; a quoted name exactly as written."""
    return name.name if isinstance(name, exp.Identifier) and name.quoted else name.name.lower()


def qualified_name(table: exp.Table) -> str | None:
    parts = [table.args.get(key) for key in TABLE_NAME_KEYS]
    if parts[-1] is None:
        return None
    named = [part for part in parts if part is not None]
    if any(
        not isinstance(part, exp.Identifier)
        or part.args.get(TEMPORARY_KEY)
        or part.args.get(GLOBAL_KEY)
        for part in named
    ):
        return None
    return ".".join(folded(part) for part in named)


@dataclass(frozen=True)
class CommonTables:
    first_position: Mapping[tuple[str, bool], int]
    position_of: Mapping[int, int]


def common_tables(declared: exp.With) -> CommonTables:
    held = declared.meta.get(COMMON_TABLES_META)
    if not isinstance(held, CommonTables):
        first: dict[tuple[str, bool], int] = {}
        for position, common in enumerate(declared.expressions):
            named = common.args[ALIAS_KEY].this
            first.setdefault((named.name, bool(named.quoted)), position)
        positions = {id(common): index for index, common in enumerate(declared.expressions)}
        held = CommonTables(first, positions)
        declared.meta[COMMON_TABLES_META] = held
    return held


def is_in_reach(name: tuple[str, bool], inner: exp.Expr, outer: exp.Expr) -> bool:
    if isinstance(outer, exp.With):
        tables = common_tables(outer)
        position = tables.position_of[id(inner)]
        reach = position + 1 if outer.args.get(RECURSIVE_KEY) else position
        return tables.first_position.get(name, reach) < reach
    declared = outer.args.get(WITH_KEY)
    if declared is None or declared is inner:
        return False
    return name in common_tables(declared).first_position


def names_a_common_table(table: exp.Table) -> bool:
    name = table.this
    if (
        not isinstance(name, exp.Identifier)
        or table.args.get(DB_KEY)
        or table.args.get(CATALOG_KEY)
    ):
        return False
    wanted = (name.name, bool(name.quoted))
    inner: exp.Expr = table
    while (outer := inner.parent) is not None:
        if is_in_reach(wanted, inner, outer):
            return True
        inner = outer
    return False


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
    alias = node.args.get(ALIAS_KEY)
    named = alias.this if isinstance(alias, exp.TableAlias) else None
    if not isinstance(named, exp.Identifier) or not named.name:
        return frozenset()
    return frozenset({folded(named)})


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


@dataclass(frozen=True)
class SourcesInView:
    count: int
    by_name: Mapping[str, tuple[Source, ...]]
    restricted: bool
    permitted_by_all: frozenset[str] | None


def sources_in_view(select: exp.Select, restrictions: Restrictions) -> SourcesInView:
    sources = joined_sources(select, restrictions)
    by_name: dict[str, list[Source]] = {}
    for source in sources:
        for name in source.names:
            by_name.setdefault(name, []).append(source)
    permitted = [source.permitted for source in sources if source.permitted is not None]
    return SourcesInView(
        len(sources),
        {name: tuple(owners) for name, owners in by_name.items()},
        bool(permitted),
        frozenset.intersection(*permitted) if permitted else None,
    )


class SelectViews:
    def __init__(self, restrictions: Restrictions) -> None:
        self._restrictions = restrictions
        self._views: dict[int, SourcesInView] = {}

    def of(self, select: exp.Select) -> SourcesInView:
        view = self._views.get(id(select))
        if view is None:
            view = sources_in_view(select, self._restrictions)
            self._views[id(select)] = view
        return view

    def around(self, node: exp.Expr) -> list[SourcesInView]:
        return [self.of(select) for select in enclosing_selects(node)]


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


def output_names(query: exp.Query) -> Iterator[exp.Identifier]:
    for select in query.selects:
        named = select.args.get(ALIAS_KEY) if isinstance(select, exp.Alias) else select.this
        if isinstance(select, exp.Alias | exp.Column) and isinstance(named, exp.Identifier):
            yield named


def is_the_same_name(one: exp.Identifier, other: exp.Identifier) -> bool:
    if one.quoted or other.quoted:
        return bool(one.quoted and other.quoted) and one.name == other.name
    return one.name.lower() == other.name.lower()


def names_an_output(column: exp.Column) -> bool:
    ordered = column.parent
    order = ordered.parent if isinstance(ordered, exp.Ordered) else None
    query = order.parent if isinstance(order, exp.Order) else None
    if not isinstance(query, exp.Select | exp.SetOperation):
        return False
    name = column.this
    return isinstance(name, exp.Identifier) and any(
        is_the_same_name(name, output) for output in output_names(query)
    )


def column_is_permitted(column: exp.Column, views: SelectViews) -> bool:
    in_view = views.around(column)
    name = folded(column.this)
    qualifier = ".".join(folded(part) for part in column.parts[:-1])
    if qualifier:
        owners = [owner for view in in_view for owner in view.by_name.get(qualifier, ())]
        return bool(owners) and all(
            owner.permitted is None or name in owner.permitted for owner in owners
        )
    if names_an_output(column):
        return True
    if not in_view:
        return False
    restricted = [view for view in in_view if view.restricted]
    if not restricted:
        return True
    return in_view[0].count <= 1 and all(
        view.permitted_by_all is not None and name in view.permitted_by_all for view in restricted
    )


def nearest_select_is_unrestricted(node: exp.Expr, views: SelectViews) -> bool:
    nearest = next(enclosing_selects(node), None)
    return nearest is not None and not views.of(nearest).restricted


def reads_only_permitted_columns(statement: exp.Expr, restrictions: Restrictions) -> bool:
    views = SelectViews(restrictions)
    for column in statement.find_all(exp.Column):
        if not column_is_permitted(column, views):
            return False
    for positional in statement.find_all(*POSITIONAL_COLUMNS):
        if isinstance(positional.parent, exp.Count | exp.Column):
            continue
        if not nearest_select_is_unrestricted(positional, views):
            return False
    for join in statement.find_all(exp.Join):
        implicit = join.args.get(USING_KEY) or join.method == "NATURAL"
        if implicit and not nearest_select_is_unrestricted(join, views):
            return False
    return True


def caps_rows_at(statement: exp.Expr, maximum: int) -> bool:
    limit = statement.args.get(LIMIT_KEY)
    if limit is None and isinstance(statement, exp.Subquery):
        return caps_rows_at(statement.this, maximum)
    if not isinstance(limit, exp.Limit | exp.Fetch):
        return False
    options = limit.args.get(LIMIT_OPTIONS_KEY)
    if options is not None and (options.args.get(PERCENT_KEY) or options.args.get(WITH_TIES_KEY)):
        return False
    if limit.args.get(LIMIT_EXPRESSIONS_KEY):
        return False
    count = limit.args.get(FETCH_COUNT_KEY if isinstance(limit, exp.Fetch) else LIMIT_COUNT_KEY)
    if not isinstance(count, exp.Literal) or count.is_string:
        return False
    digits = str(count.this)
    if not (digits.isascii() and digits.isdigit()):
        return False
    significant = digits.lstrip("0")
    return len(significant) <= len(str(maximum)) and int(significant or "0") <= maximum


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
        if not caps_rows_at(statement, policy.maximum_limit):
            found.add(LIMIT_MISSING_OR_TOO_LARGE)
    return found


def spacing_is_plain(sql: str, tokens: list[Token]) -> bool:
    position = 0
    between = []
    for token in tokens:
        between.append(sql[position : token.start])
        position = token.end + 1
    between.append(sql[position:])
    return all(character in PLAIN_SPACING for gap in between for character in gap)


def violations(sql: str, policy: SqlPolicy) -> tuple[str, ...]:
    """Refuses text over ``MAX_SQL_LENGTH`` characters, and spacing a database reads as a name."""
    if len(sql) > MAX_SQL_LENGTH:
        return (SQL_TOO_LONG,)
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
    elif not spacing_is_plain(sql, tokens):
        return (NOT_PARSABLE,)
    return tuple(code for code in REPORTING_ORDER if code in found)


def schema_of_policy(policy: SqlPolicy) -> dict[str, list[str] | None]:
    columns = policy.column_restrictions or {}
    return {
        table: None if table not in columns else sorted(columns[table])
        for table in sorted(policy.allowed_tables)
    }
