"""The other numbers that the README quotes. The times depend on the computer."""

import statistics
import time

import duckdb
import sqlglot

from quake_analyst.warehouse import Worker

FUNCTIONS = "select count(distinct function_name) from duckdb_functions() where function_type = 'scalar'"


def seconds(call, *args, **options) -> float:
    started = time.perf_counter()
    call(*args, **options)
    return time.perf_counter() - started


def after_a_kill(worker: Worker) -> float:
    worker.child.kill()
    worker.child.wait()
    return seconds(worker.run, "SELECT 1")


if __name__ == "__main__":
    print("DuckDB's scalar functions:", duckdb.sql(FUNCTIONS).fetchall()[0][0])
    for depth in (16, 17, 18):
        nested = "SELECT " + "DATE(" * depth + "'2026-12-25'" + ")" * depth
        times = [seconds(sqlglot.parse, nested, read="duckdb") for _ in range(3)]
        print(f"Parsing {depth} nested DATE( calls: {statistics.median(times):.1f} s, median of 3")
    worker = Worker()
    worker.run("SELECT 1")
    starts = [after_a_kill(worker) for _ in range(20)]
    print(f"A query that needs a new process: {statistics.median(starts):.2f} s, median of {len(starts)}")
