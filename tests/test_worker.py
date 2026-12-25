"""Layer 2, a connection with nothing to give away, and layer 3, a process that can always be killed."""

import time

import duckdb
import pytest
from attacks import BOMBS, FORBIDDEN, SITES

from quake_analyst import worker as child
from quake_analyst.warehouse import SNAPSHOT, Worker


@pytest.fixture(scope="module")
def worker():
    worker = Worker(seconds=2)
    worker.run("SELECT 1")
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


@pytest.mark.parametrize("sql", BOMBS.values(), ids=BOMBS)
def test_an_expensive_query_is_stopped(worker, sql):
    started = time.monotonic()
    assert worker.run(sql)["status"] in ("timeout", "error")
    assert time.monotonic() - started < 4
    assert worker.run("SELECT count(*) FROM plants")["rows"] == [[10]]


def test_a_huge_result_is_refused(worker):
    text = "SELECT name AS s FROM suppliers"
    for _ in range(6):
        text = f"SELECT s||s||s||s AS s FROM ({text})"
    assert "over 1 MB" in worker.run(text)["error"]


def test_json_has_no_infinity(worker):
    assert worker.run("SELECT 1 / 0, 0.0 / 0, 1.5::DOUBLE, 1.5::DECIMAL(3, 1)")["rows"] == [[None, None, 1.5, 1.5]]


def test_dates_are_text(worker):
    reply = worker.run("SELECT DATE '2026-12-21', TIMESTAMP '2026-12-21 08:30:00', INTERVAL 1 DAY")
    assert reply["rows"] == [["2026-12-21", "2026-12-21T08:30:00", "1 day, 0:00:00"]]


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


def test_a_process_that_dies_during_a_query_gets_one_more_try(worker, tmp_path):
    broken = Worker()
    broken.command = [broken.command[0], "-c", f"input(); open({str(tmp_path / 'tries')!r}, 'a').write('x')"]
    assert broken.run("SELECT 1") == {"status": "error", "error": "the database did not start"}
    assert (tmp_path / "tries").read_text() == "xx"


def test_a_broken_database_ends_the_process():
    class Broken:
        def execute(self, sql):
            raise duckdb.FatalException("database has been invalidated")

    with pytest.raises(duckdb.FatalException):
        child.answer(Broken(), "SELECT 1")


def test_the_process_does_not_know_our_environment(monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "secret")
    curious = Worker()
    curious.command = [curious.command[0], "-c", "import json, os; input(); print(json.dumps(dict(os.environ)))"]
    environment = curious.run("SELECT 1")
    assert "PYTHONPATH" in environment
    assert "SOME_API_KEY" not in environment


def test_every_forbidden_query_leaves_the_process_alive(worker):
    process = worker.child
    for group in FORBIDDEN.values():
        for sql in group.values():
            assert worker.run(sql)["status"] == "rejected"
    assert worker.child is process
