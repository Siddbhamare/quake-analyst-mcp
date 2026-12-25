"""The three tools, called in-process through the MCP client."""

import json
import re

import pytest
from attacks import BOMBS
from mcp import Client

from quake_analyst import guard, server
from quake_analyst.warehouse import Worker, catalog

pytestmark = pytest.mark.anyio


@pytest.fixture
async def client():
    async with Client(server.mcp) as connected:
        yield connected


async def query(client, sql, question="a test"):
    return await client.call_tool("run_query", {"sql": sql, "question": question})


async def test_there_are_three_tools_and_all_say_they_only_read(client):
    tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    assert set(tools) == {"list_tables", "describe_table", "run_query"}
    assert all(tool.annotations.read_only_hint and tool.description for tool in tools.values())
    assert tools["run_query"].input_schema["required"] == ["sql", "question"]


async def test_the_rules_reach_the_client(client):
    for rule in ("query_id", "not verified", "2026-12-25", "synthetic", "cannot"):
        assert rule in client.instructions
    assert len(client.instructions) < 4096  # Claude Code cuts off the rest


async def test_the_allowlist_and_the_catalog_are_the_same_tables(client):
    tables = (await client.call_tool("list_tables", {})).structured_content["result"]
    assert {table["name"] for table in tables} == set(catalog()) == guard.TABLES
    assert next(t for t in tables if t["name"] == "dim_earthquakes")["row_count"] == 1543


async def test_every_table_and_column_is_described(client):
    for name, table in catalog().items():
        assert table["description"]
        columns = (await client.call_tool("describe_table", {"name": name})).structured_content["result"]
        assert columns
        assert all(column["description"] for column in columns)


async def test_describing_an_unknown_table_is_an_error(client, trace_rows):
    result = await client.call_tool("describe_table", {"name": "salaries"})
    assert result.is_error
    assert "there is no table 'salaries'; the tables are dim_earthquakes" in result.content[0].text
    assert [(row["tool"], row["status"]) for row in trace_rows()] == [("describe_table", "rejected")]


async def test_an_answer_points_to_its_log_row(client, trace_rows):
    result = (await query(client, "SELECT count(*) AS n FROM dim_earthquakes", "How many quakes?")).structured_content
    assert (result["columns"], result["rows"], result["row_count"], result["truncated"]) == (["n"], [[1543]], 1, False)
    assert re.fullmatch(r"q_[0-9a-f]{8}", result["query_id"])
    [row] = trace_rows()
    assert (row["query_id"], row["status"], row["row_count"]) == (result["query_id"], "ok", 1)
    assert (row["question"], row["sql"]) == ("How many quakes?", "SELECT count(*) AS n FROM dim_earthquakes")
    assert (row["latency_ms"], row["session_id"]) == (result["elapsed_ms"], server.SESSION)


@pytest.mark.parametrize(
    ("sql", "status", "message"),
    [
        ("DROP TABLE plants", "rejected", "send exactly one SELECT statement"),
        ("SELECT * FROM salaries", "rejected", "there is no table 'salaries'"),
        ("SELECT nam FROM plants", "error", 'Binder Error: Referenced column "nam" not found'),
        (BOMBS["cross join"], "timeout", "stopped after 1.5 seconds"),
    ],
)
async def test_a_failed_query_is_logged_and_explained(client, trace_rows, monkeypatch, sql, status, message):
    monkeypatch.setattr(server, "worker", Worker(seconds=1.5))
    result = await query(client, sql)
    [row] = trace_rows()
    assert result.is_error
    assert f"{status}: {message}" in result.content[0].text
    assert f"[{row['query_id']}]" in result.content[0].text
    assert (row["status"], row["row_count"]) == (status, None)
    assert message in row["error"]
    server.worker.child.kill()


async def test_no_log_no_answer(client, monkeypatch):
    def full_disk(**_):
        raise OSError("no space left on device")

    monkeypatch.setattr(server.traces, "record", full_disk)
    result = await query(client, "SELECT 4242 AS n")
    assert result.is_error
    assert "4242" not in result.content[0].text
    assert "no space left" not in result.content[0].text  # a bug or a full disk is not the visitor's business


async def test_arguments_have_limits(client):
    assert (await query(client, "SELECT 1" + " " * 5000)).is_error
    assert (await query(client, "SELECT 1", "x" * 1001)).is_error


@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
async def test_old_and_new_clients_both_work(mode):
    async with Client(server.mcp, mode=mode) as connected:
        result = await query(connected, "SELECT 1 AS n")
    assert json.loads(result.content[0].text)["rows"] == [[1]]
