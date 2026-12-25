"""Layer 1: what may run. DuckDB itself is the judge of whether the rewritten query means the same."""

import duckdb
import pytest
import sqlglot
from attacks import FORBIDDEN, SITES
from legit import CALLS, LEGIT

from quake_analyst import guard
from quake_analyst.guard import Rejected, validate
from quake_analyst.warehouse import SNAPSHOT
from quake_analyst.worker import connect


@pytest.fixture(scope="module")
def db():
    with connect(str(SNAPSHOT)) as connection:
        yield connection


@pytest.mark.parametrize(
    "sql",
    [pytest.param(sql, id=f"{group}: {name}") for group, items in FORBIDDEN.items() for name, sql in items.items()],
)
def test_forbidden_sql_is_rejected(sql):
    with pytest.raises(Rejected):
        validate(sql)


@pytest.mark.parametrize("sql", FORBIDDEN["the current time"].values(), ids=FORBIDDEN["the current time"])
def test_the_message_says_which_date_to_use(sql):
    with pytest.raises(Rejected, match="write DATE '2026-12-25'"):
        validate(sql)


@pytest.mark.parametrize("sql", LEGIT.values(), ids=LEGIT)
def test_an_allowed_query_gives_the_same_rows(db, sql):
    expected = db.execute(sql).fetchall()
    assert expected
    assert sorted(map(str, db.execute(validate(sql)).fetchall())) == sorted(map(str, expected))


@pytest.mark.parametrize("call", CALLS)
def test_an_allowed_function_gives_the_same_result(db, call):
    sql = f"SELECT {call} AS x FROM {SITES}"
    assert db.execute(validate(sql)).fetchall() == db.execute(sql).fetchall()


def test_no_function_is_allowed_without_a_test():
    trees = [sqlglot.parse_one(validate(f"SELECT {call} FROM {SITES}"), read="duckdb") for call in CALLS]
    used = {type(node) for tree in trees for node in tree.walk()}
    assert guard.FUNCTIONS - used == set()


@pytest.mark.parametrize("limit", ["", "LIMIT 5000", "LIMIT 1000 * 1000", "LIMIT 5000 --"])
def test_at_most_1000_rows_and_one_that_says_there_are_more(db, limit):
    assert len(db.execute(validate(f"SELECT event_id FROM dim_earthquakes {limit}")).fetchall()) == 1001


def test_a_smaller_limit_stays(db):
    assert len(db.execute(validate("SELECT event_id FROM dim_earthquakes LIMIT 7")).fetchall()) == 7


def test_order_survives_the_outer_limit():
    with duckdb.connect(config={"threads": "8"}) as big:
        big.execute("CREATE TABLE plants AS SELECT hash(range)::VARCHAR AS plant_id FROM range(1000000)")
        sql = "SELECT plant_id FROM plants ORDER BY plant_id DESC"
        assert big.execute(validate(sql)).fetchall() == big.execute(f"{sql} LIMIT 1001").fetchall()
