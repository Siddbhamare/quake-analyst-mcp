"""The frozen snapshot, and the only way to query it."""

import functools
import json
import os
import select
import subprocess
import sys
import threading
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).parents[1]
AS_OF = "2026-12-25"
SNAPSHOT = ROOT / "data" / f"gold_snapshot_{AS_OF.replace('-', '')}.duckdb"
SECONDS = 15
MAX_PROCESS_BYTES = 500_000_000  # DuckDB's own memory limit does not count everything it allocates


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
            deadline = time.monotonic() + self.seconds  # for both tries together
            # The process can be gone for a reason that has nothing to do with this query, so try twice.
            reply = self._ask(sql, deadline) or self._ask(sql, deadline)
            return reply or {"status": "error", "error": "the database did not start"}

    def _ask(self, sql: str, deadline: float) -> dict | None:
        new = self.child is None or self.child.poll() is not None
        if new:
            self.child = subprocess.Popen(  # noqa: S603
                [*self.command, str(os.getpid())],
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                # No keys in the child. UTC like the data, or a TIMESTAMPTZ would depend on this computer's time zone.
                env={"PYTHONPATH": os.pathsep.join(sys.path), "TZ": "UTC"},
            )
        line = ""
        try:
            self.child.stdin.write(json.dumps(sql) + "\n")
            self.child.stdin.flush()
            answer = select.poll()
            answer.register(self.child.stdout, select.POLLIN)
            while not answer.poll(50):
                if memory(self.child.pid) > MAX_PROCESS_BYTES:
                    # Earlier queries leave memory behind. So only a query that is alone in its process is to blame.
                    return {"status": "error", "error": "stopped, because it needed too much memory"} if new else None
                if time.monotonic() > deadline:
                    error = f"stopped after {self.seconds:g} seconds: filter or join less"
                    return {"status": "timeout", "error": error}
            line = self.child.stdout.readline()
            return json.loads(line) if line.endswith("\n") else None
        except BrokenPipeError:
            return None
        finally:
            if not line.endswith("\n"):  # its answer could still come, and the next question would read it
                self.child.kill()
                self.child.wait()


def memory(pid: int) -> int:
    """The bytes a process holds. It cannot watch this itself: while C code builds a row, its Python threads wait."""
    try:
        if sys.platform == "linux":
            return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        ps = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)  # noqa: S603, S607
        return int(ps.stdout or 0) * 1024
    except OSError:  # a macOS sandbox does not start ps. The time limit and DuckDB's own memory limit still hold.
        return 0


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
