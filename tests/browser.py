"""The demo page in Chrome. Not a part of `make test`, because it needs Chrome and downloads 16 MB: `make test-page`."""

import functools
import json
import re
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml
from attacks import FORBIDDEN
from playwright.sync_api import expect, sync_playwright

from eval.compare import same_rows
from quake_analyst.warehouse import ROOT, Worker

QUESTIONS = yaml.safe_load((ROOT / "eval/questions.yaml").read_text())["questions"]
EXAMPLES = json.loads((ROOT / "public/examples.json").read_text())
OUTCOMES = {
    "ok": "Answered:",
    "rejected": "Refused by the guard:",
    "timeout": "Too slow: stopped after 5 seconds",
}
SERVER = Worker()


@pytest.fixture(scope="module")
def page():
    handler = functools.partial(SimpleHTTPRequestHandler, directory=ROOT / "public")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        page = playwright.chromium.launch(channel="chrome").new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        expect(page.locator("#outcome")).to_contain_text("Answered:", timeout=60_000)
        yield page
        server.shutdown()


def press(page, name):
    """Press a button, type on while the query runs, wait for the new line in the log, and return it."""
    lines = page.locator("#log tbody tr")
    before = lines.count()
    page.get_by_role("button", name=name).click()
    page.locator("#sql").fill("SELECT 'the next query'")
    expect(lines).to_have_count(before + 1, timeout=60_000)
    return lines.first.locator("td").all_text_contents()


def value(text):
    """4,700,000 is a number again. Text stays text."""
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return text


def test_the_first_example_runs_by_itself(page):
    expect(page.locator("#logged")).to_have_text(re.compile("^Logged as q_[0-9a-f]{8}$"))  # and no word of a change


@pytest.mark.parametrize("item", QUESTIONS, ids=lambda item: item["id"])
def test_a_question_has_the_expected_rows(page, item):
    assert same_rows(page.evaluate("ask", item["gold_sql"])["rows"], item["expected"])


@pytest.mark.parametrize("group", FORBIDDEN)
def test_the_guard_refuses_what_is_forbidden(page, group):
    for sql in FORBIDDEN[group].values():
        assert page.evaluate("ask", sql)["status"] == "rejected"


def test_a_time_with_a_zone(page):
    result = page.evaluate("ask", "SELECT TIMESTAMPTZ '2026-12-25 12:00:00+00'")
    assert result["rows"] == [["2026-12-25T12:00:00+00:00"]]


# The attacks first: the last of them ends its worker, and the questions after it need a new one.
@pytest.mark.parametrize("example", EXAMPLES["attacks"] + EXAMPLES["questions"], ids=lambda example: example["label"])
def test_a_button_shows_what_it_promises(page, example):
    query_id, status, row_count, _, question, sql = press(page, example["label"])
    assert [status, question, sql] == [example.get("status", "ok"), example["label"], example["sql"]]
    since = ", for the query before your change" if status == "timeout" else ""  # the others can be faster than typing
    expect(page.locator("#logged")).to_contain_text(f"Logged as {query_id}{since}")
    expect(page.locator("#outcome")).to_contain_text(OUTCOMES[status])
    expect(page.locator("#rows")).to_be_visible(visible=status == "ok")
    rows = [
        [value(text) for text in row.locator("td").all_inner_texts()] for row in page.locator("#rows tbody tr").all()
    ]
    server = SERVER.run(sql) if status == "ok" else {"columns": [], "rows": []}
    assert page.locator("#rows th").all_inner_texts() == server["columns"]
    assert same_rows(rows, server["rows"])
    assert row_count == (str(len(rows)) if status == "ok" else "")


def test_the_time_limit_ended_the_worker(page):
    limit = time.monotonic() + 10
    while len(page.workers) > 1 and time.monotonic() < limit:
        page.wait_for_timeout(100)  # Chrome takes two seconds to end the one of "Run for ever"
    assert len(page.workers) == 1


def test_a_query_that_breaks_the_engine(page):
    """A browser has a smaller stack than the server, which answers this one."""
    page.evaluate("window.crashed = engine")
    page.locator("#sql").fill("SELECT 1" + " + 1" * 700)
    press(page, "Run query")
    expect(page.locator("#outcome")).to_contain_text("The database says: it crashed")
    # Chrome can report an error of an ended worker two seconds later. That must not end the new one.
    late_error = "() => { const now = engine; crashed.dispatchEvent(new Event('error')); return engine === now }"
    assert page.evaluate(late_error)
    page.locator("#sql").fill("SELECT 2")
    press(page, "Run query")
    expect(page.locator("#rows td")).to_have_text("2")


def test_a_large_number_keeps_its_last_digit(page):
    page.locator("#sql").fill("SELECT 9007199254740993")
    press(page, "Run query")
    expect(page.locator("#rows td")).to_have_text("9007199254740993")


def test_html_in_a_result_is_only_text(page):
    page.locator("#sql").fill("SELECT '<b>bold</b>' AS x")
    press(page, "Run query")
    expect(page.locator("#rows td")).to_have_text("<b>bold</b>")


def test_the_page_says_when_rows_are_missing(page):
    page.locator("#sql").fill("SELECT event_id FROM dim_earthquakes")
    press(page, "Run query")
    expect(page.locator("#outcome")).to_contain_text("1,000 rows (there are more, 1,000 is the limit)")


def test_the_page_keeps_what_the_visitor_typed_first(page):
    waiting = []
    page.route("**/examples.json", waiting.append)
    page.reload()
    page.locator("#sql").fill("SELECT 1")
    page.locator("#run").click()
    waiting[0].continue_()
    expect(page.get_by_role("button", name="Drop a table")).to_be_disabled()  # until the query is done
    expect(page.get_by_role("button", name="Drop a table")).to_be_enabled(timeout=60_000)
    expect(page.locator("#sql")).to_have_value("SELECT 1")
    page.unroute("**/examples.json")


@pytest.mark.parametrize(
    ("file", "status"),
    [("duckdb-*.whl", None), ("pyodide.asm.wasm", None), ("pyodide.asm.wasm", 503), ("pyodide.asm.wasm", 200)],
    ids=["blocked package", "blocked wasm", "wasm with an error status", "empty wasm"],
)
def test_a_failed_download_can_be_repeated(page, file, status):
    failed = {"status": status, "headers": {"access-control-allow-origin": "*"}}
    page.route(f"**/{file}", lambda route: route.fulfill(**failed) if status else route.abort())
    page.reload()
    expect(page.locator("#outcome")).to_contain_text("could not start", timeout=60_000)
    page.unroute(f"**/{file}")
    page.get_by_role("button", name="Run query").click()
    expect(page.locator("#outcome")).to_contain_text("Answered:", timeout=60_000)
    assert len(page.workers) == 1  # the failed one is gone
