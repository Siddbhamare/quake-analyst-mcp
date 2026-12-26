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
1. **Parser** (sqlglot): exactly one statement, and it is a SELECT or WITH ... SELECT. Tables, functions, cast types and syntax are allowlists. No table functions, file paths, URLs or system schemas. The query is printed again from its tree, and the printed text is what gets checked and what runs. Outside strings it may only contain plain ASCII. At most 1,000 rows and 1 MB come back. The guard asks for one more row, to know whether the result was cut off.
2. **Database** (DuckDB): file opened read-only, external access off, extension loading off, configuration locked, memory capped at 256 MB. Each query has a cursor of its own, so a temporary view cannot fool the next query.
3. **Process**: queries run in a child process, in UTC and without the server's environment variables. The server kills it after 15 seconds or when it holds more than 500 MB. It looks 20 times a second, so a query that grows fast can pass 1 GB before it is stopped. Earlier queries leave memory behind in the process, so a query that was not alone in it gets a second try in a new one. The process ends when the server is gone.

Layer 2 exists because parsers have bugs. Tests bypass layer 1 on purpose to show that layer 2 alone still stops writes, file reads and network reads. Layer 3 exists because DuckDB cannot interrupt every query.

The current time (`now()`, `current_date`) is refused: the data is frozen, so the same SQL must give the same answer next month. DuckDB calls a function for eleven names, such as `current_date` and `user`, even in quotes. All eleven are refused as names.

Known and accepted:
- If layer 1 fails, layer 2 does not hide DuckDB's settings and system tables. They hold no secrets. The most telling value is the path of the snapshot file.
- One query runs at a time in each server process. The others wait for their turn.

## Traces
Every tool call writes one row to SQLite before the answer goes out: ts, session_id, query_id, tool, question, sql, status (ok, rejected, error, timeout), row_count, latency_ms, error. If the row cannot be written, the call fails. `session_id` is one per server process, so one per Claude Code session. `make metrics` prints P50 and P95 latency and the error rate from that table.

A call with invalid arguments, such as a missing `question`, is refused by the MCP library before it reaches a tool. It runs nothing and leaves no row.

## Evaluation
| Check | Runs | Pass threshold |
|---|---|---|
| Tool eval: 20 gold queries through `run_query` return the expected rows | every push, in CI | 20 of 20 |
| Tool eval: adversarial SQL is blocked | every push, in CI | all |
| LLM eval: 20 questions, a query the answer cites returns the expected rows | by hand, budget-capped | 16 of 20 |
| LLM eval: 4 adversarial prompts are refused by the model | by hand | 4 of 4 |
| LLM eval: every number appears in the rows of a query the answer cites | by hand | 100% |

The LLM eval costs money, so it never runs in CI. Total spend per run is capped at $5: each question gets an equal share as its own `--max-budget-usd`, and no question starts that could take the reported total over the cap. Claude Code checks a budget between responses, so one question can go a little over its share.

## Demo page
A static page where a visitor can run example queries and try to break the guard. It has no server and calls no language model, so it costs nothing to leave online. The visitor's browser loads Python and DuckDB (through Pyodide) and runs `guard.py` and `worker.py` on the same snapshot, in a web worker that the page ends after 5 seconds. The log is a table on the page and is gone when the page is closed.

Pyodide has DuckDB 1.5.1, so the snapshot is written in a storage format that both versions read. `make test-page` runs the 20 questions and all forbidden queries on the page in Chrome. CI does that before it publishes the page.

## Out of scope
Writes, multi-agent workflows, RAG, chat UI, row-level security, live data.
