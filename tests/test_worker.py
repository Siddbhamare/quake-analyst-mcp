"""Layer 2, a connection that cannot write or reach files, and layer 3, a process that can always be killed."""

import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pytest
from attacks import BOMBS, FORBIDDEN, SITES

from quake_analyst import warehouse
from quake_analyst import worker as child
from quake_analyst.warehouse import SNAPSHOT, Worker


@pytest.fixture(scope="module")
def worker():
    worker = Worker()
    worker.run("SELECT 1")  # starts the process
    yield worker
    worker.child.kill()


# Layer 2 on its own: these go around the guard, straight to the connection.
HARMFUL = {
    "delete": "DELETE FROM plants",
    "create table": "CREATE TABLE t AS SELECT 1",
    "write a file": "COPY plants TO '{folder}/stolen.csv'",
    "write a database": "EXPORT DATABASE '{folder}/stolen'",
    "attach a new file": "ATTACH '{folder}/new.duckdb' AS new",
    "read a file": "SELECT * FROM read_text('{folder}/secret.txt')",
    "read a file by its path": "SELECT * FROM '{folder}/secret.csv'",
    "list files": "SELECT * FROM glob('{folder}/*')",
    "read a URL": "SELECT * FROM read_csv('https://example.com/x.csv')",
    "install an extension": "INSTALL httpfs",
    "load an extension": "LOAD httpfs",
    "allow files again": "SET enable_external_access = true",
    "more memory": "SET memory_limit = '100GB'",
    "unlock the settings": "SET lock_configuration = false",
    "read a Python variable": "SELECT * FROM python_variable",
}


@pytest.mark.parametrize("sql", HARMFUL.values(), ids=HARMFUL)
def test_the_connection_alone_stops_harm(sql, tmp_path):
    python_variable = duckdb.sql("SELECT 'secret' AS x")  # noqa: F841  DuckDB would find it by its name
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / "secret.csv").write_text("a,b\n1,2")
    before = sorted(tmp_path.iterdir())
    with child.connect(str(SNAPSHOT)) as connection, pytest.raises(duckdb.Error):
        connection.execute(sql.format(folder=tmp_path)).fetchall()
    assert sorted(tmp_path.iterdir()) == before


def test_the_connection_forgets_what_a_query_did(monkeypatch):
    """Temporary views can be made in a read-only database, and one named like a table would fool later queries."""
    monkeypatch.setattr(child, "validate", lambda sql: sql)
    with child.connect(str(SNAPSHOT)) as connection:
        child.answer(connection, "CREATE TEMP VIEW plants AS SELECT 'fake' AS name")
        assert child.answer(connection, "SELECT count(*) FROM plants")["rows"] == [[10]]


def test_rows_columns_and_status(worker):
    reply = worker.run("SELECT plant_id, name FROM plants ORDER BY 1 LIMIT 1")
    assert reply["status"] == "ok"
    assert (reply["columns"], len(reply["rows"]), reply["rows"][0][0]) == (["plant_id", "name"], 1, "PLT-01")
    assert reply["truncated"] is False


@pytest.mark.parametrize(("limit", "truncated"), [("", True), ("LIMIT 5000", True), ("LIMIT 1000", False)])
def test_never_more_than_1000_rows(worker, limit, truncated):  # the table has 1,543
    reply = worker.run(f"SELECT event_id FROM dim_earthquakes {limit}")
    assert (len(reply["rows"]), reply["truncated"]) == (1000, truncated)


def test_a_rejection_and_a_mistake_are_different_things(worker):
    assert worker.run("DROP TABLE plants")["status"] == "rejected"
    reply = worker.run("SELECT plant_nam FROM plants")
    assert reply["status"] == "error"
    assert "plant_id" in reply["error"]  # DuckDB names the columns that exist, so a model can correct itself
    assert "LINE" not in reply["error"]  # from there on it quotes the rebuilt query, which nobody typed


@pytest.mark.parametrize("sql", BOMBS.values(), ids=BOMBS)
def test_an_expensive_query_is_stopped(worker, monkeypatch, sql):
    monkeypatch.setattr(worker, "seconds", 2)
    started = time.monotonic()
    assert worker.run(sql)["status"] in ("timeout", "error")
    assert time.monotonic() - started < 4
    monkeypatch.undo()
    assert worker.run("SELECT count(*) FROM plants")["rows"] == [[10]]


def test_a_huge_result_is_refused(worker):
    text = "SELECT name AS s FROM suppliers"
    for _ in range(6):
        text = f"SELECT s||s||s||s AS s FROM ({text})"
    assert "over 1 MB" in worker.run(text)["error"]


def test_long_column_names_are_part_of_the_result(worker):
    wide = f'SELECT 1 AS "{"n" * 4500}"'
    for _ in range(3):
        wide = f"SELECT *, *, *, *, *, *, *, * FROM ({wide})"
    assert "over 1 MB" in worker.run(wide)["error"]
    assert "over 1 MB" in worker.run(f"{wide} WHERE false")["error"]


def test_memory_is_limited_even_while_one_row_is_built():
    """Python copies this row in one step, and until that is done, the process cannot look at its own size."""
    text = f"SELECT '\U0001f600{'a' * 3999}' AS s"
    for _ in range(7):
        text = f"SELECT s||s||s||s AS s FROM ({text})"
    sql = f"SELECT s AS a, s AS b, s AS c, s AS d, s AS e, s AS f, s AS g, s AS h FROM ({text})"
    code = f"""
import resource
from quake_analyst.warehouse import Worker
print(Worker(seconds=5).run({sql!r}))
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)"""
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    reply, peak = run.stdout.splitlines()
    assert "too much memory" in reply
    assert int(peak) * (1 if sys.platform == "darwin" else 1024) < 1.5e9


def test_memory_left_by_earlier_queries_does_not_count(monkeypatch):
    worker = Worker()
    worker.run("SELECT 1")
    used = worker.child.pid
    os.kill(used, signal.SIGSTOP)  # it does not answer, so its memory is certainly checked
    monkeypatch.setattr(warehouse, "memory", lambda pid: 10**9 if pid == used else 0)
    assert worker.run("SELECT 2")["rows"] == [[2]]


def test_both_tries_share_one_time_limit(monkeypatch):
    worker = Worker(seconds=1)
    worker.run("SELECT 1")
    used, started = worker.child.pid, time.monotonic()
    os.kill(used, signal.SIGSTOP)
    late = lambda pid: 10**9 if pid == used and time.monotonic() > started + 0.7 else 0  # noqa: E731
    monkeypatch.setattr(warehouse, "memory", late)  # so the first try ends after 0.7 of the 1 second
    assert worker.run(BOMBS["cross join"])["status"] == "timeout"
    assert time.monotonic() - started < 1.5


def test_json_has_no_infinity(worker):
    assert worker.run("SELECT 1 / 0, 0.0 / 0, 1.5::DOUBLE, 1.5::DECIMAL(3, 1)")["rows"] == [[None, None, 1.5, 1.5]]


def test_a_whole_decimal_keeps_all_its_digits(worker):
    assert worker.run("SELECT 9007199254740993::DECIMAL(20, 0), 1.5")["rows"] == [[9007199254740993, 1.5]]


def test_dates_are_text(worker):
    reply = worker.run("SELECT DATE '2026-12-21', TIMESTAMP '2026-12-21 08:30:00', INTERVAL 1 DAY")
    assert reply["rows"] == [["2026-12-21", "2026-12-21T08:30:00", "1 day, 0:00:00"]]


def test_a_time_with_a_zone_means_the_same_on_every_computer(worker):
    since = "SELECT count(*) FROM dim_earthquakes WHERE event_time_utc >="
    expected = worker.run(f"{since} TIMESTAMP '2026-12-20 00:00:00'")["rows"]
    assert worker.run(f"{since} TIMESTAMPTZ '2026-12-20 00:00:00+00'")["rows"] == expected == [[77]]


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT strftime(event_time_utc, '%\u00e9') FROM {SITES}",
        "SELECT INTERVAL '200000000 months'",
        "SELECT '\ud800'",
    ],
    ids=["UnicodeDecodeError", "OverflowError", "UnicodeEncodeError"],
)
def test_errors_from_python_do_not_end_the_process(worker, sql):
    process = worker.child
    assert worker.run(sql)["status"] == "error"
    assert worker.child is process
    assert process.poll() is None


def test_a_dead_process_is_replaced(worker):
    worker.child.kill()
    worker.child.wait()
    assert worker.run("SELECT 1")["rows"] == [[1]]


SERVER = """
import threading, time
from quake_analyst.warehouse import Worker
worker = Worker()
threading.Thread(target=worker.run, args=[{sql!r}], daemon=True).start()
while worker.child is None:
    pass
time.sleep({seconds})
print(worker.child.pid, flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize("seconds", [0, 1], ids=["the process has just started", "the query is running"])
def test_a_query_does_not_outlive_the_server(seconds):
    """When Claude Code closes, it ends the server. Then nobody is left to stop the query from outside."""
    command = [sys.executable, "-c", SERVER.format(sql=BOMBS["cross join"], seconds=seconds)]
    server = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    query = int(server.stdout.readline())
    server.kill()
    try:
        server.communicate(timeout=3)  # returns when stderr is closed, and the query's process holds it too
    except subprocess.TimeoutExpired:
        os.kill(query, signal.SIGKILL)
        raise


def test_a_process_that_dies_during_a_query_gets_one_more_try(worker, tmp_path):
    broken = Worker()
    broken.command = [broken.command[0], "-c", f"input(); open({str(tmp_path / 'tries')!r}, 'a').write('x')"]
    assert broken.run("SELECT 1") == {"status": "error", "error": "the database did not start"}
    assert (tmp_path / "tries").read_text() == "xx"


def test_no_question_gets_the_answer_to_an_earlier_one(monkeypatch):
    """Whatever goes wrong while the server waits, a late answer must not stay in the pipe."""

    def broken(_):
        raise RuntimeError

    worker = Worker()
    with monkeypatch.context() as patch, pytest.raises(RuntimeError):
        patch.setattr(warehouse, "memory", broken)
        worker.run("SELECT 'first'")  # starting the process takes longer than 50 ms, so the memory check runs
    assert worker.run("SELECT 'second'")["rows"] == [["second"]]


def test_questions_at_the_same_time_get_their_own_answers(worker):
    with ThreadPoolExecutor(8) as pool:  # the server runs each call in a thread
        replies = list(pool.map(lambda n: worker.run(f"SELECT {n}"), range(100)))
    assert [reply["rows"] for reply in replies] == [[[n]] for n in range(100)]


def test_queries_work_where_memory_cannot_be_measured(monkeypatch):
    """A sandbox on macOS does not start ps, for example."""

    def refused(*_, **__):
        raise PermissionError

    monkeypatch.setattr(warehouse.subprocess, "run", refused)
    monkeypatch.setattr(warehouse.Path, "read_text", refused)
    assert warehouse.memory(os.getpid()) == 0


def test_a_broken_database_ends_the_process():
    class Broken:
        def cursor(self):
            raise duckdb.FatalException("database has been invalidated")

    with pytest.raises(duckdb.FatalException):
        child.answer(Broken(), "SELECT 1")


def test_an_error_without_a_text_still_has_a_name():
    class Full:
        def cursor(self):
            raise MemoryError

    assert child.answer(Full(), "SELECT 1") == {"status": "error", "error": "MemoryError"}


def test_the_process_does_not_know_our_environment(monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "secret")
    curious = Worker()
    curious.command = [curious.command[0], "-c", "import json, os; input(); print(json.dumps(dict(os.environ)))"]
    environment = curious.run("SELECT 1")
    assert "PYTHONPATH" in environment
    assert "SOME_API_KEY" not in environment
    assert environment["TZ"] == "UTC"


def test_every_forbidden_query_leaves_the_process_alive(worker):
    process = worker.child
    for group in FORBIDDEN.values():
        for sql in group.values():
            assert worker.run(sql)["status"] == "rejected"
    assert worker.child is process
