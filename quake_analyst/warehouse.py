"""The frozen snapshot, and the only way to query it."""

import functools
import json
import os
import select
import subprocess
import sys
import threading
from pathlib import Path

import duckdb

from quake_analyst.traces import ON_VERCEL

ROOT = Path(__file__).parents[1]
AS_OF = "2026-12-25"
SNAPSHOT = ROOT / "data" / f"gold_snapshot_{AS_OF.replace('-', '')}.duckdb"
SECONDS = 5 if ON_VERCEL else 15  # a normal query takes milliseconds, and visitors share one small machine


class Worker:
    """Layer 3: run queries in a child process, because killing a process is the one stop that always works.

    DuckDB cannot interrupt every query, and nothing interrupts a parser that is stuck.
    """

    def __init__(self, snapshot: Path = SNAPSHOT, seconds: float = SECONDS):
        self.command = [sys.executable, "-m", "quake_analyst.worker", str(snapshot)]
        self.seconds = seconds
        self.lock = threading.Lock()  # one query at a time
        self.child: subprocess.Popen | None = None

    def run(self, sql: str) -> dict:
        """Always returns a status: ok, rejected, error or timeout."""
        with self.lock:
            # The process can be gone for a reason that has nothing to do with this query, so try twice.
            return self._ask(sql) or self._ask(sql) or {"status": "error", "error": "the database did not start"}

    def _ask(self, sql: str) -> dict | None:
        if self.child is None or self.child.poll() is not None:
            self.child = subprocess.Popen(  # noqa: S603
                self.command,
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                env={"PYTHONPATH": os.pathsep.join(sys.path)},  # and nothing else: no keys in the child
            )
        try:
            self.child.stdin.write(json.dumps(sql) + "\n")
            self.child.stdin.flush()
        except BrokenPipeError:
            return None
        ready, _, _ = select.select([self.child.stdout], [], [], self.seconds)
        line = self.child.stdout.readline() if ready else ""
        if line.endswith("\n"):
            return json.loads(line)
        self.child.kill()
        exit_code = self.child.wait()
        if not ready:
            return {
                "status": "timeout",
                "error": f"stopped after {self.seconds:g} seconds: filter or join less",
            }
        if exit_code == 3:
            return {"status": "error", "error": "stopped, because it needed too much memory"}
        return None


@functools.cache
def catalog() -> dict:
    """What the model may know about each table. The snapshot never changes, so one look is enough."""
    with duckdb.connect(str(SNAPSHOT), read_only=True) as connection:
        tables = connection.execute("select table_name, comment from duckdb_tables() order by 1").fetchall()
        columns = connection.execute(
            "select table_name, column_name, data_type, comment from duckdb_columns() order by 1, column_index"
        ).fetchall()
        return {
            table: {
                "description": description,
                "row_count": connection.execute(f"select count(*) from {table}").fetchone()[0],  # noqa: S608
                "columns": [
                    {"column": name, "type": kind, "description": text}
                    for owner, name, kind, text in columns
                    if owner == table
                ],
            }
            for table, description in tables
        }
