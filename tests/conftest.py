import pytest

from quake_analyst import traces


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def trace_file(tmp_path, monkeypatch):
    """Every test writes to its own trace database, never to the real one."""
    path = tmp_path / "traces.sqlite"
    monkeypatch.setenv("TRACES_DB", str(path))
    return path


@pytest.fixture
def trace_rows(trace_file):
    def read():
        connection = traces.connect(trace_file)
        try:
            return [dict(row) for row in connection.execute("select * from traces")]
        finally:
            connection.close()

    return read
