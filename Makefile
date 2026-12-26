# Run everything from the repo root.
.DEFAULT_GOAL := help
.PHONY: help setup lint test eval-tools compare-guards check metrics page serve test-page snapshot eval-llm score-llm

help: ## list the commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-15s %s\n", $$1, $$2}'

setup: ## install Python 3.12 and the locked packages into .venv
	uv sync

lint: ## ruff
	uv run ruff check .
	uv run ruff format --check .

test: ## pytest: the guard, the worker, the tools, the traces and the scorer
	uv run pytest -q

eval-tools: ## the 20 gold queries and the 4 forbidden ones, through the MCP tools. No model, no cost
	uv run python -m eval.run_tools

compare-guards: ## the same attacks through three simpler guards
	uv run python -m eval.compare_guards

check: lint test eval-tools ## what CI runs, except test-page

metrics: ## P50 and P95 latency and the error rate, from the trace table
	uv run python -m quake_analyst.metrics

page: ## pack the code and data that the demo page runs in the browser
	uv run python -m scripts.pack_page

serve: page ## the demo page on http://localhost:8001
	uv run python -m http.server 8001 --bind 127.0.0.1 --directory public

test-page: page ## the questions and the attacks once more, on the demo page. Needs Chrome and an internet connection
	uv run --group page pytest -q tests/browser.py

snapshot: ## freeze the gold tables again: make snapshot PIPELINE=../quake-supplier-exposure/data/quake.duckdb
	uv run python scripts/export_snapshot.py $(PIPELINE)

eval-llm: ## COSTS MONEY, up to about 5 USD: ask Claude all 24 questions, headless
	uv run python -m eval.run_llm

score-llm: ## score the newest eval-llm run. No model, no cost
	uv run python -m eval.score_llm
