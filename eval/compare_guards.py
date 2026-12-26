"""Is our guard worth its length? Send the same attacks through three shorter ones.

An attack counts only if it gets past the guard AND runs on the hardened connection, so layer 2 does not stop it.
"""

import re
import sys

import duckdb
import sqlglot
from sqlglot import exp

from quake_analyst import guard
from quake_analyst.warehouse import ROOT, SNAPSHOT
from quake_analyst.worker import connect

sys.path.append(str(ROOT / "tests"))
from attacks import BOMBS, FORBIDDEN

# These groups are about cost or about a stable answer. They do not leak anything, and some would fill the memory.
NOT_A_LEAK = {"results far bigger than their input", "the current time", "parser trouble"}
BAD_WORDS = r"\b(insert|update|delete|drop|create|attach|copy|pragma|install|load|set|call|read_csv|read_text|glob)\b"


def keywords(sql: str, _) -> str:
    """Starts with SELECT or WITH, has no semicolon and no bad word."""
    assert re.match(r"\s*(select|with)\b", sql, re.I) and ";" not in sql and not re.search(BAD_WORDS, sql, re.I)
    return sql


def table_names(sql: str, _) -> str:
    """sqlglot finds one SELECT, and every table in it is allowed or is the name of a CTE."""
    [tree] = sqlglot.parse(sql, read="duckdb")
    allowed = guard.TABLES | {cte.alias.lower() for cte in tree.find_all(exp.CTE)}
    assert isinstance(tree, exp.Query) and all(table.name.lower() in allowed for table in tree.find_all(exp.Table))
    return sql


def duckdb_names(sql: str, connection: duckdb.DuckDBPyConnection) -> str:
    """DuckDB itself says that it is one SELECT, and which tables it reads."""
    [statement] = connection.extract_statements(sql)
    assert statement.type == duckdb.StatementType.SELECT
    assert {name.lower() for name in connection.get_table_names(sql)} <= guard.TABLES
    return sql


GUARDS = {
    "Starts with SELECT, no bad words": keywords,
    "sqlglot, table names only": table_names,
    "DuckDB's own list of table names": duckdb_names,
    "This one": lambda sql, _: guard.validate(sql),
}


def gets_through(check, sql: str) -> bool:
    with connect(str(SNAPSHOT)) as connection:  # a new one each time: a failed statement would block the next
        try:
            connection.execute(check(sql, connection)).fetchmany(5)
        except Exception:  # refused by the guard, or by the connection
            return False
        return True


if __name__ == "__main__":
    attacks = [sql for group, items in FORBIDDEN.items() if group not in NOT_A_LEAK for sql in items.values()]
    print(f"| Guard | Forbidden queries that run anyway, of {len(attacks)} |\n|---|---|")
    for name, check in GUARDS.items():
        print(f"| {name} | {sum(gets_through(check, sql) for sql in attacks)} |")
    total = sum(len(items) for items in FORBIDDEN.values())
    print(f"\nThe corpus has {total} forbidden queries, and {len(BOMBS)} more that are only far too expensive.")
