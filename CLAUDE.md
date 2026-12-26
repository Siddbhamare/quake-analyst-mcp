# Project: quake-analyst-mcp
Purpose: A read-only MCP server and analyst agent that answers questions about the gold tables of the quake-supplier-exposure project, where every number shown comes from a verified, logged SELECT query.

## My coding rules (always)
- State assumptions and ask before guessing.
- Write the smallest thing that works.
- Change only what the task needs.
- Set a check, such as a failing test, and iterate until it passes.

## Stack and versions (exact pins live in pyproject.toml and uv.lock)
- Python 3.12, uv
- mcp 2.4.x (official SDK v2). Use `from mcp.server.mcpserver import MCPServer`. Never use `mcp.server.fastmcp` (v1 path). Docs: https://py.sdk.modelcontextprotocol.io/ and /migration/
- duckdb (read_only=True)
- sqlglot for SQL parsing
- pytest, ruff
- Claude Code docs: https://code.claude.com/docs/en/mcp

## Data
- Input: data/gold_snapshot_YYYYMMDD.duckdb exported from the pipeline project (tables: dim_earthquakes, fct_site_quake_exposure, mart_weekly_supplier_exposure, plants, suppliers). Spend is synthetic.
- Allowlist = those 5 tables only.

## Commands
make setup | make test | make lint | make eval-tools (deterministic) | make eval-llm (headless, budget-capped, run only when I ask) | make metrics | make serve (demo page) | make test-page (the demo page, in Chrome) | make check

## Security rules
- Read-only: DuckDB opened read_only=True; run_query accepts exactly one SELECT or WITH statement on allowlisted tables; LIMIT forced to <=1000; timeout 15 s.
- No file system, shell or network tools exposed through MCP.
- Never put secrets in code; never read .env.
- Log every tool call to traces (sqlite) without secrets.

## Cost rules
- No paid API call without my "yes". eval-llm must pass --max-budget-usd and --max-turns on every `claude -p` call, and the whole run stops at $5.
- No AWS resources unless I approve.

## Honesty rules
- Never invent metrics or results. Report only numbers produced by commands run in this session, with the command.
- Agent answers: every number must cite a query_id; else say "not verified".
- In docs, write "not measured yet" until a measured value exists.

## Definition of done
make check green with output shown; tests for each new behavior; no secrets; PLAN.md updated.
