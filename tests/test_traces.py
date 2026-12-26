import pytest

from quake_analyst import metrics, traces


@pytest.fixture
def db(tmp_path):
    return tmp_path / "traces.sqlite"


def add(db, status, latency_ms, tool="run_query"):
    traces.record(db, session_id="s1", tool=tool, status=status, latency_ms=latency_ms)


def test_row_keeps_every_field(db):
    traces.record(
        db,
        session_id="s1",
        query_id="q1",
        tool="run_query",
        question="how many?",
        sql="select 1",
        status="error",
        row_count=None,
        latency_ms=3.5,
        error="boom",
    )
    row = traces.connect(db).execute("select * from traces").fetchone()
    assert (row["query_id"], row["question"], row["status"], row["error"]) == (
        "q1",
        "how many?",
        "error",
        "boom",
    )
    assert row["ts"].endswith("+00:00")


def test_unknown_status_is_refused(db):
    with pytest.raises(Exception, match="CHECK constraint"):
        add(db, "fine", 1)


def test_the_demo_keeps_only_the_newest_rows(db, monkeypatch):
    """Its disk is small, and when a row cannot be written, no call gets an answer."""
    monkeypatch.setattr(traces, "ON_VERCEL", True)
    monkeypatch.setattr(traces, "DEMO_ROWS", 3)
    for ms in range(10):
        add(db, "ok", ms)
    assert [row["latency_ms"] for row in traces.connect(db).execute("select * from traces")] == [7, 8, 9]


def test_metrics_match_hand_computed_values(db):
    # 20 ok calls with latencies 1..20 ms. Nearest rank: P50 is the 10th value, P95 is the 19th.
    for ms in range(1, 21):
        add(db, "ok", ms)
    add(db, "error", 500)
    add(db, "timeout", 15000)
    add(db, "rejected", 1)
    add(db, "rejected", 1)
    add(db, "ok", 9999, tool="list_tables")  # other tools do not count
    assert metrics.summarize(db) == {
        "calls": 24,
        "ok": 20,
        "rejected_by_guard": 2,
        "error_rate": round(2 / 24, 4),
        "p50_ms": 10,
        "p95_ms": 19,
    }


def test_metrics_on_an_empty_table(db):
    assert metrics.summarize(db) == {"calls": 0}
