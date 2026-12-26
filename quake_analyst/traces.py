"""One SQLite row per tool call. A number in an answer is only as good as the row it points to."""

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

ON_VERCEL = "VERCEL" in os.environ  # there, /tmp is the only folder that can be written to, and it does not last
DEMO_ROWS = 1000  # /tmp is small. Without a limit, a flood of queries would fill it, and then no call gets an answer
SCHEMA = """
create table if not exists traces (
    ts          text not null,
    session_id  text not null,
    query_id    text,
    tool        text not null,
    question    text,
    sql         text,
    status      text not null check (status in ('ok', 'rejected', 'error', 'timeout')),
    row_count   integer,
    latency_ms  real not null,
    error       text
)
"""
COLUMNS = "ts session_id query_id tool question sql status row_count latency_ms error".split()
INSERT = f"insert into traces values ({', '.join(f':{column}' for column in COLUMNS)})"  # noqa: S608


def default_path() -> Path:
    return Path(os.environ.get("TRACES_DB", "/tmp/traces.sqlite" if ON_VERCEL else "traces/traces.sqlite"))  # noqa: S108


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute(SCHEMA)
    return connection


def record(path: Path | None = None, **fields) -> None:
    row = dict.fromkeys(COLUMNS) | {"ts": datetime.now(UTC).isoformat(timespec="milliseconds")} | fields
    if ON_VERCEL:
        print(json.dumps(row), flush=True)  # so that the row at least reaches Vercel's log
    connection = connect(path)
    try:
        with connection:
            connection.execute(INSERT, row)
            if ON_VERCEL:
                connection.execute("delete from traces where rowid <= last_insert_rowid() - ?", [DEMO_ROWS])
    finally:
        connection.close()
