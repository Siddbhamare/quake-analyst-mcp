"""Layer 1: decide whether a query may run, and return the exact text to run.

Everything is an allowlist. Syntax, functions, cast types and tables that are not named here do not run.
"""

import logging
import re

import sqlglot
from sqlglot import exp

from quake_analyst.warehouse import AS_OF

logging.getLogger("sqlglot").setLevel(logging.ERROR)  # its warnings would copy the query into our logs

MAX_CHARS = 5_000
MAX_ROWS = 1_000
TABLES = {
    "dim_earthquakes",
    "fct_site_quake_exposure",
    "mart_weekly_supplier_exposure",
    "plants",
    "suppliers",
}

SYNTAX = {
    # the shape of a query
    exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery, exp.With, exp.CTE, exp.From, exp.Join, exp.Table,
    exp.TableAlias, exp.Where, exp.Group, exp.Having, exp.Qualify, exp.Order, exp.Ordered, exp.Limit, exp.Offset,
    exp.Distinct, exp.Window, exp.WindowSpec, exp.WithinGroup, exp.IgnoreNulls, exp.Filter,
    # names and values
    exp.Column, exp.Identifier, exp.Star, exp.Alias, exp.Literal, exp.Null, exp.Boolean, exp.Interval, exp.Var,
    exp.Paren, exp.Tuple, exp.Cast, exp.TryCast, exp.DataType, exp.DataTypeParam,
    # operators
    exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.NullSafeEQ, exp.NullSafeNEQ,
    exp.Is, exp.In, exp.Between, exp.Like, exp.ILike, exp.Exists, exp.Case, exp.If,
    exp.Add, exp.Sub, exp.Mul, exp.Div, exp.IntDiv, exp.Mod, exp.Neg, exp.DPipe,
}  # fmt: skip
# Left out on purpose: anything that reads files or engine state, and anything whose result can be far bigger than
# its input. replace(), lpad() and range() get past DuckDB's memory limit and cannot be interrupted.
FUNCTIONS = {
    exp.Count, exp.CountIf, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Median, exp.PercentileCont, exp.Mode, exp.Stddev,
    exp.Variance, exp.Corr, exp.ArgMax, exp.ArgMin, exp.AnyValue, exp.LogicalAnd, exp.LogicalOr, exp.GroupConcat,
    exp.RowNumber, exp.Rank, exp.DenseRank, exp.PercentRank, exp.Ntile, exp.Lag, exp.Lead, exp.FirstValue,
    exp.LastValue,
    exp.Round, exp.Ceil, exp.Floor, exp.Trunc, exp.Abs, exp.Sign, exp.Greatest, exp.Least, exp.Sqrt, exp.Pow, exp.Ln,
    exp.Log, exp.Exp, exp.Pi, exp.Radians, exp.Degrees, exp.Sin, exp.Cos, exp.Asin, exp.Acos, exp.Atan2,
    exp.Coalesce, exp.Nullif, exp.Upper, exp.Lower, exp.Length, exp.Trim, exp.Substring, exp.Left, exp.Right,
    exp.Concat, exp.SplitPart, exp.StrPosition, exp.StartsWith, exp.EndsWith, exp.Contains, exp.RegexpLike,
    exp.DateTrunc, exp.TimestampTrunc, exp.DateDiff, exp.Extract, exp.Year, exp.Quarter, exp.Month, exp.Week,
    exp.Day, exp.DayOfWeek, exp.Hour, exp.Dayname, exp.Monthname, exp.LastDay, exp.TimeToStr,
}  # fmt: skip
UNTYPED_FUNCTIONS = {"date_part"}  # sqlglot has no class for it
CLOCK = (
    exp.CurrentDate,
    exp.CurrentTime,
    exp.CurrentTimestamp,
    exp.CurrentDatetime,
    exp.Localtime,
    exp.Localtimestamp,
)
# For these names DuckDB calls a function when no column has the name, even if it is in quotes.
CLOCK_NAMES = {"current_date", "current_time", "current_timestamp", "localtime", "localtimestamp"}
SESSION_NAMES = {"current_catalog", "current_role", "current_schema", "current_user", "session_user", "user"}
T = exp.DataType.Type
TYPES = {
    T.INT,
    T.BIGINT,
    T.FLOAT,
    T.DOUBLE,
    T.DECIMAL,
    T.TEXT,
    T.BOOLEAN,
    T.DATE,
    T.TIMESTAMPNTZ,
    T.TIMESTAMPTZ,
}
STRING_OR_NAME = re.compile(r"""'(?:[^']|'')*'|("(?:[^"]|"")*")""")


class Rejected(ValueError):
    """The query is not allowed. The message is safe to show."""


def validate(sql: str) -> str:
    """Return the exact SQL to run, or raise Rejected with the reason."""
    if len(sql) > MAX_CHARS:
        raise Rejected(f"the query is longer than {MAX_CHARS} characters")
    # Rebuild the text from its tree, which drops comments and odd spacing, and put our own LIMIT around it.
    # Then parse the rebuilt text and check that: the text we check is the text that runs.
    # The limit is one row more than we return, because that is how we know whether something was cut off.
    final = f'SELECT * FROM ({_render(_parse(sql))}) AS "q" LIMIT {MAX_ROWS + 1}'  # noqa: S608
    tree = _parse(final)
    if _render(tree) != final:
        raise Rejected("the query changes meaning when it is rewritten")
    # Only strings may hold other characters. DuckDB reads a zero-width space as a space, where sqlglot sees one long
    # word, and the two do not lower-case all letters alike.
    if re.search(r"[^ -~]", STRING_OR_NAME.sub(r"\1", final)):
        raise Rejected("use plain ASCII outside of strings")
    for node in tree.walk():
        _check(node)
    return final


def _parse(sql: str) -> exp.Expression:
    try:
        trees = [t for t in sqlglot.parse(sql, read="duckdb") if t is not None and not isinstance(t, exp.Semicolon)]
    except Exception:  # on hostile input sqlglot also raises IndexError, ValueError and RecursionError
        raise Rejected("the query could not be parsed") from None
    if len(trees) != 1 or not isinstance(trees[0], exp.Query):
        raise Rejected("send exactly one SELECT statement")
    return trees[0]


def _render(tree: exp.Expression) -> str:
    try:
        return tree.sql(dialect="duckdb", identify=True, comments=False)
    except Exception:
        raise Rejected("the query is nested too deeply") from None


def _check(node: exp.Expression) -> None:
    name = node.name.lower() if isinstance(node, (exp.Anonymous, exp.Identifier)) else ""
    if name in CLOCK_NAMES and node.arg_key == "alias":
        raise Rejected(f"{name} is not allowed as a name: use another one")
    if isinstance(node, CLOCK) or name in CLOCK_NAMES or (name == "now" and isinstance(node, exp.Anonymous)):
        raise Rejected(f"the data ends on {AS_OF}: write DATE '{AS_OF}' instead of asking for the current time")
    if name in SESSION_NAMES:
        raise Rejected(f"{name} is not allowed")
    if isinstance(node, exp.Anonymous):
        if name not in UNTYPED_FUNCTIONS:
            raise Rejected(f"function {name}() is not allowed")
    elif type(node) not in SYNTAX and type(node) not in FUNCTIONS:
        raise Rejected(f"{node.sql_name() if isinstance(node, exp.Func) else node.key.upper()} is not allowed")

    if isinstance(node, exp.DataType) and node.this not in TYPES:
        raise Rejected("that type is not allowed in a cast")
    if isinstance(node, exp.With) and node.args.get("recursive"):
        raise Rejected("WITH RECURSIVE is not allowed")
    if isinstance(node, exp.Table):
        if not isinstance(node.this, exp.Identifier):
            raise Rejected("table functions are not allowed")
        if node.db or node.catalog:
            raise Rejected("use the bare table name, without a schema or database")
        if node.name.lower() not in TABLES | _visible_ctes(node):
            raise Rejected(f"there is no table {node.name!r}; the tables are {', '.join(sorted(TABLES))}")


def _visible_ctes(node: exp.Expression) -> set[str]:
    """The CTE names that a table reference can see. Inside a CTE only the earlier ones count, as in DuckDB.

    A flat set of all CTE names is not enough: `WITH duckdb_tables AS (SELECT * FROM duckdb_tables) ...` would pass
    and read the system view.
    """
    names: set[str] = set()
    while (parent := node.parent) is not None:
        with_ = parent.args.get("with_")
        if isinstance(node, exp.CTE):
            names |= {cte.alias.lower() for cte in parent.expressions[: node.index]}
        elif with_ is not None and with_ is not node:
            names |= {cte.alias.lower() for cte in with_.expressions}
        node = parent
    return names
