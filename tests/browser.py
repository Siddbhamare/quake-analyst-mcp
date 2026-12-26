"""The demo page in Chrome. Not a part of `make test`, because it needs Chrome and downloads 16 MB: `make test-page`."""

import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml
from attacks import FORBIDDEN
from playwright.sync_api import expect, sync_playwright

from eval.compare import same_rows
from quake_analyst.warehouse import ROOT

QUESTIONS = yaml.safe_load((ROOT / "eval/questions.yaml").read_text())["questions"]
EXAMPLES = json.loads((ROOT / "public/examples.json").read_text())
OUTCOMES = {
    "ok": "Answered:",
    "rejected": "Refused by the guard:",
    "timeout": "Allowed by the guard, but stopped after 5",
}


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


@pytest.mark.parametrize("item", QUESTIONS, ids=lambda item: item["id"])
def test_a_question_has_the_expected_rows(page, item):
    assert same_rows(page.evaluate("ask", item["gold_sql"])["rows"], item["expected"])


@pytest.mark.parametrize("group", FORBIDDEN)
def test_the_guard_refuses_what_is_forbidden(page, group):
    for sql in FORBIDDEN[group].values():
        assert page.evaluate("ask", sql)["status"] == "rejected"


@pytest.mark.parametrize("example", EXAMPLES["questions"] + EXAMPLES["attacks"], ids=lambda example: example["label"])
def test_a_button_shows_what_it_promises(page, example):
    page.get_by_role("button", name=example["label"]).click()
    expect(page.locator("#outcome")).to_contain_text(OUTCOMES[example.get("status", "ok")], timeout=60_000)
    query_id = page.locator("#logged").inner_text().removeprefix("Logged as ")
    assert query_id in page.locator("#log tbody tr").first.text_content()


def test_a_failed_download_can_be_repeated(page):
    page.route("**/duckdb-*.whl", lambda route: route.abort())
    page.reload()
    expect(page.locator("#outcome")).to_contain_text("could not be loaded", timeout=60_000)
    page.unroute("**/duckdb-*.whl")
    page.get_by_role("button", name="Run query").click()
    expect(page.locator("#outcome")).to_contain_text("Answered:", timeout=60_000)
