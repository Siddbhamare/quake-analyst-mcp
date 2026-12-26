"""The process that runs queries: one JSON line in, one JSON line out. It holds no secrets and may be killed."""

import itertools
import json
import math
import os
import sys
import threading
import time
from decimal import Decimal

import duckdb

from quake_analyst.guard import MAX_ROWS, Rejected, validate

MAX_RESULT_BYTES = 1_000_000  # a row limit does not limit the size of a row


def connect(path: str) -> duckdb.DuckDBPyConnection:
    """Layer 2: no writes, no files and no network, whatever SQL reaches it."""
    return duckdb.connect(
        path,
        read_only=True,
        config={
            "enable_external_access": "false",  # no files, URLs, ATTACH, COPY, INSTALL or LOAD
            "autoload_known_extensions": "false",
            "autoinstall_known_extensions": "false",
            "allow_community_extensions": "false",
            "allow_persistent_secrets": "false",  # never read ~/.duckdb/stored_secrets
            "python_enable_replacements": "false",  # a table name must not resolve to a Python variable
            "memory_limit": "256MB",
            "threads": "2",
            "temp_directory": "",  # nothing spills to disk
            "lock_configuration": "true",  # and no SQL can change any of the above
        },
    )


def answer(connection: duckdb.DuckDBPyConnection, sql: str) -> dict:
    try:
        cursor = connection.cursor().execute(validate(sql))  # a cursor of its own: nothing temporary stays behind
        rows, size = [], 0
        names = [column[0] for column in cursor.description]  # a thousand long names are a big result too
        for row in itertools.chain([names], iter(cursor.fetchone, None)):  # not fetchall(): stop before it is too much
            rows.append([plain(value) for value in row])
            size += len(json.dumps(rows[-1]))
            if size > MAX_RESULT_BYTES:
                raise ValueError("the result is over 1 MB: select fewer or shorter columns")
    except Rejected as error:
        return {"status": "rejected", "error": str(error)}
    except duckdb.FatalException:
        raise  # this database object is broken now. Exit, and the parent starts a new process.
    except Exception as error:  # besides duckdb.Error, DuckDB's client raises UnicodeDecodeError and OverflowError
        # It often names the column that was meant. From "LINE 1" on it quotes the rebuilt query, which nobody typed.
        text = str(error).split("\n\nLINE ")[0][:500]
        return {"status": "error", "error": text or type(error).__name__}  # a MemoryError has no text
    names, *rows = rows
    return {"status": "ok", "columns": names, "rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS}


def plain(value):
    """A value that JSON can hold."""
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)  # a float has 16 digits, a DECIMAL up to 38
    if isinstance(value, float) and not math.isfinite(value):
        return None  # in DuckDB 1/0 is infinity, and JSON has no word for that
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def exit_with(server: int) -> None:
    """Only the server stops a slow query. Without it, the query would run on for hours."""
    while os.getppid() == server:
        time.sleep(0.2)
    os._exit(1)


if __name__ == "__main__":
    threading.Thread(target=exit_with, args=[int(sys.argv[2])], daemon=True).start()
    database = connect(sys.argv[1])
    for line in sys.stdin:
        print(json.dumps(answer(database, json.loads(line))), flush=True)
