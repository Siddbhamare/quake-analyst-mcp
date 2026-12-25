"""Latency and error rate, read from the trace table. Run with `make metrics`."""

import math

from quake_analyst import traces


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile: always a latency that really happened."""
    ordered = sorted(values)
    return ordered[math.ceil(q * len(ordered)) - 1]


def summarize(path=None) -> dict:
    connection = traces.connect(path)
    try:
        calls = connection.execute("select status, latency_ms from traces where tool = 'run_query'").fetchall()
    finally:
        connection.close()
    if not calls:
        return {"calls": 0}
    ok = [c["latency_ms"] for c in calls if c["status"] == "ok"]
    failed = sum(c["status"] in ("error", "timeout") for c in calls)
    return {
        "calls": len(calls),
        "ok": len(ok),
        "rejected_by_guard": sum(c["status"] == "rejected" for c in calls),
        "error_rate": round(failed / len(calls), 4),
        "p50_ms": percentile(ok, 0.50) if ok else None,
        "p95_ms": percentile(ok, 0.95) if ok else None,
    }


if __name__ == "__main__":
    for name, value in summarize().items():
        print(f"{name:<18} {value}")
