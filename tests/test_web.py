"""The same tools over HTTP."""

import json

import httpx2
import pytest

from quake_analyst import server
from quake_analyst.warehouse import ROOT, Worker
from quake_analyst.web import app

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def http():
    """ASGITransport does not start the app, so do that here, once: the MCP session manager can only run once."""
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx2.AsyncClient(transport=transport, base_url="http://localhost:8001") as client:
            yield client


def call(sql):
    params = {"name": "run_query", "arguments": {"sql": sql, "question": "a test"}}
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}


async def test_the_page(http):
    response = await http.get("/")
    assert response.status_code == 200
    assert "Quake analyst" in response.text


async def test_a_query_from_the_page_is_logged_like_any_other(http, trace_rows):
    response = await http.post("/api/query", json={"sql": "SELECT 1 AS n", "question": "a test"})
    assert (response.status_code, response.json()["rows"]) == (200, [[1]])
    assert [row["query_id"] for row in trace_rows()] == [response.json()["query_id"]]


EXAMPLES = json.loads((ROOT / "public/examples.json").read_text())


@pytest.mark.parametrize("example", EXAMPLES["questions"], ids=lambda example: example["label"])
async def test_every_example_on_the_page_has_an_answer(http, example):
    response = await http.post("/api/query", json={"sql": example["sql"], "question": example["label"]})
    assert response.status_code == 200
    assert response.json()["row_count"] >= 1


@pytest.mark.parametrize("example", EXAMPLES["attacks"], ids=lambda example: example["label"])
async def test_every_attack_on_the_page_fails(http, monkeypatch, example):
    monkeypatch.setattr(server, "worker", Worker(seconds=1.5))
    response = await http.post("/api/query", json={"sql": example["sql"], "question": example["label"]})
    assert response.status_code == 400
    assert f" {example['status']}: " in response.json()["error"]
    server.worker.child.kill()


async def test_a_rejection_reaches_the_page(http):
    response = await http.post("/api/query", json={"sql": "DROP TABLE plants", "question": "a test"})
    assert response.status_code == 400
    assert "rejected: send exactly one SELECT statement" in response.json()["error"]


@pytest.mark.parametrize("body", ["", "{", "[]", "null", "1", "{}", '{"sql": 1}', '{"sql": "SELECT 1"}', b"\xff"])
async def test_a_bad_request_is_the_visitors_mistake(http, body):
    response = await http.post("/api/query", content=body)
    assert response.status_code == 400
    assert response.json()["error"]


async def test_a_bug_shows_no_details(http, monkeypatch):
    def broken(**_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(server.traces, "record", broken)
    response = await http.post("/api/query", json={"sql": "SELECT 1", "question": "a test"})
    assert (response.status_code, response.json()) == (500, {"error": "Something went wrong on the server."})


async def test_the_mcp_endpoint_needs_no_session(http):
    response = await http.post("/mcp", json=call("SELECT 1 AS n"))
    assert response.json()["result"]["structuredContent"]["rows"] == [[1]]


async def test_the_mcp_endpoint_answers_only_under_its_own_name(http):
    assert (await http.post("/mcp", json=call("SELECT 1"), headers={"host": "attacker.example"})).status_code == 421
    assert (
        await http.post("/mcp", json=call("SELECT 1"), headers={"origin": "https://attacker.example"})
    ).status_code == 403
