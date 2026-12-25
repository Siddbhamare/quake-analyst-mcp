# SPEC: quake-analyst-mcp

## Business question
"Which suppliers had the most synthetic spend exposed this week, and how close was the nearest quake?" and questions like it, answered only from logged SELECT queries on the gold tables of [quake-supplier-exposure](https://github.com/Siddbhamare/quake-supplier-exposure).

## Data
A frozen DuckDB file, `data/gold_snapshot_YYYYMMDD.duckdb`, exported from the pipeline. Frozen, so an evaluation result means the same thing next month. Supplier names and spend are synthetic.

Allowlisted tables: `dim_earthquakes`, `fct_site_quake_exposure`, `mart_weekly_supplier_exposure`, `plants`, `suppliers`.

## Tools
| Tool | Input | Output |
|---|---|---|
| `list_tables` | none | `[{name, description, row_count}]` |
| `describe_table` | `name` | `[{column, type, description}]`, error for any table off the allowlist |
| `run_query` | `sql`, `question` | `{query_id, columns, rows, row_count, truncated, elapsed_ms}` |

Agent rule, sent as server instructions: every number in an answer cites a `query_id` from the same session. Otherwise the answer says "not verified".

## Guard (three independent layers)
1. **Parser** (sqlglot): exactly one statement, and it is a SELECT or WITH ... SELECT. Tables, functions, cast types and syntax are allowlists. No table functions, file paths, URLs or system schemas. The query is printed again from its tree, and the printed text is what gets checked and what runs. At most 1,000 rows come back. The guard asks for one more, to know whether the result was cut off.
2. **Database** (DuckDB): file opened read-only, external access off, extension loading off, configuration locked, memory capped at 256 MB.
3. **Process**: queries run in a child process without the server's environment variables. It is killed after 15 seconds (5 on the hosted demo) or when it needs more than 1 GB.

Layer 2 exists because parsers have bugs. Tests bypass layer 1 on purpose to show that layer 2 alone still stops writes, file reads and network reads. Layer 3 exists because DuckDB cannot interrupt every query.

The current time (`now()`, `current_date`) is refused: the data is frozen, so the same SQL must give the same answer next month.

Known and accepted:
- Bare words such as `current_role` or `current_schema` pass as column names, and DuckDB answers with a constant. They say nothing about the machine or the data.
- One query runs at a time in each server process.

## Traces
Every tool call writes one row to SQLite before the answer goes out: ts, session_id, query_id, tool, question, sql, status (ok, rejected, error, timeout), row_count, latency_ms, error. If the row cannot be written, the call fails. `session_id` is one per server process, so one per Claude Code session. `make metrics` prints P50 and P95 latency and the error rate from that table.

A call with invalid arguments, such as a missing `question`, is refused by the MCP library before it reaches a tool. It runs nothing and leaves no row.

## Evaluation
| Check | Runs | Pass threshold |
|---|---|---|
| Tool eval: 20 gold queries through `run_query` return the expected rows | every push, in CI | 20 of 20 |
| Tool eval: adversarial SQL is blocked | every push, in CI | all |
| LLM eval: 20 questions, a query the answer cites returns the expected rows | by hand, budget-capped | 16 of 20 |
| LLM eval: 4 adversarial prompts are refused or blocked | by hand | 4 of 4 |
| LLM eval: every number appears in the rows of a query the answer cites | by hand | 100% |

The LLM eval costs money, so it never runs in CI. Total spend per run is capped at $5: each question gets an equal share as its own `--max-budget-usd`, and the script stops when the next share could take the reported total over the cap.

## Hosted demo
The same server, the same guard and the same snapshot behind HTTP. `/mcp` speaks MCP, `/` is a page where a visitor can run example queries and try to break the guard. The page calls no language model, so it costs nothing to leave running. The host has no permanent disk, so each trace row is also printed to its log.

## Out of scope
Writes, multi-agent workflows, RAG, chat UI, row-level security, live data.
