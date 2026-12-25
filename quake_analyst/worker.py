"""The process that runs queries: one JSON line in, one JSON line out. It holds no secrets and may be killed."""

import json
import math
import os
import resource
import sys
import threading
import time
from decimal import Decimal

import duckdb

from quake_analyst.guard import MAX_ROWS, Rejected, validate

MAX_RESULT_BYTES = 1_000_000  # a row limit does not limit the size of a row
MAX_PROCESS_BYTES = 1_000_000_000  # DuckDB's own memory limit does not count everything it allocates
TOO_BIG = 3  # exit code


def connect(path: str) -> duckdb.DuckDBPyConnection:
    """Layer 2: a connection with nothing to give away, whatever SQL reaches it."""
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
        cursor = connection.execute(validate(sql))
        rows, size = [], 0
        for row in iter(cursor.fetchone, None):  # not fetchall(): stop before a huge result fills the memory
            size += len(str(row))
            if size > MAX_RESULT_BYTES:
                return {
                    "status": "error",
                    "error": "the result is over 1 MB: select fewer or shorter columns",
                }
            rows.append([plain(value) for value in row])
    except Rejected as error:
        return {"status": "rejected", "error": str(error)}
    except duckdb.FatalException:
        raise  # this database object is broken now. Exit, and the parent starts a new process.
    except Exception as error:  # besides duckdb.Error, DuckDB's client raises UnicodeDecodeError and OverflowError
        return {"status": "error", "error": str(error)[:500]}  # often names the column that was meant
    return {
        "status": "ok",
        "columns": [column[0] for column in cursor.description],
        "rows": rows[:MAX_ROWS],
        "truncated": len(rows) > MAX_ROWS,
    }


def plain(value):
    """A value that JSON can hold."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None  # in DuckDB 1/0 is infinity, and JSON has no word for that
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def exit_when_too_big() -> None:
    unit = 1 if sys.platform == "darwin" else 1024  # ru_maxrss is in bytes on macOS and in KB on Linux
    while resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit < MAX_PROCESS_BYTES:
        time.sleep(0.05)
    os._exit(TOO_BIG)


if __name__ == "__main__":
    threading.Thread(target=exit_when_too_big, daemon=True).start()
    database = connect(sys.argv[1])
    for line in sys.stdin:
        print(json.dumps(answer(database, json.loads(line))), flush=True)
