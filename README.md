# Quake analyst: SQL for a model, with a guard and a log

[![ci](https://github.com/Siddbhamare/quake-analyst-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Siddbhamare/quake-analyst-mcp/actions/workflows/ci.yml)

**[Live demo: run a query, or try to break it](https://siddbhamare.github.io/quake-analyst-mcp/)** · [Evaluation](EVAL.md) · [Spec](SPEC.md)

A language model that writes SQL is useful to an analyst and a risk to a database. It can also state a number that no query ever returned. This MCP server deals with both. Through it, Claude can read five tables and change nothing. A query that runs too long or needs too much memory is stopped. Every query result comes with a `query_id`, so that Claude can cite the logged query behind each number.

It was built for one question: *which suppliers had the most spend exposed to an earthquake this week, and how close was the nearest quake?* The tables come from [quake-supplier-exposure](https://github.com/Siddbhamare/quake-supplier-exposure), a pipeline that loads the USGS earthquake feed every day.

> **The company is invented.** Its 10 plants, 48 suppliers and all spend are synthetic, and every spend column says so in its name. The earthquakes are real, frozen on 25 December 2026.

[![The demo page: example questions, attacks to try, an SQL box and a result with its query ID](docs/demo.png)](https://siddbhamare.github.io/quake-analyst-mcp/)

There is no server behind the demo. Your browser runs the same guard, the same query code and the same database file.

## How it works

```mermaid
flowchart LR
    client[Claude Code<br>the MCP client] -->|SQL and the question| server[MCP server<br>3 tools]
    subgraph child [A process that can be killed]
        guard[Guard<br>allowlist] -->|rebuilt SQL| db[(DuckDB<br>read-only snapshot)]
    end
    server --> guard
    db -->|rows| server
    server -->|one row per call| traces[(Trace table<br>SQLite)]
    server -->|rows and query_id| client
    gate[CI gate<br>on every push] -.->|20 questions, 4 forbidden requests| server
```

| Tool | Input | Output |
|---|---|---|
| `list_tables` | | name, description and row count of each table |
| `describe_table` | `name` | column, type and description of each column |
| `run_query` | `sql`, `question` | `query_id`, `columns`, `rows`, `row_count`, `truncated`, `elapsed_ms` |

The server also sends the model its rules: cite a `query_id` after every number, write "not verified" where there is none, describe a table before querying it, and say that spend is synthetic. The model does not need this repository. The table and column descriptions are all it gets, so they say what one row means and what must not be added up.

## What a query has to get through

1. **The guard** ([guard.py](quake_analyst/guard.py)) parses the query, prints it again from the tree, and checks the printed text: one SELECT, five tables, and a list of allowed functions, casts and syntax. Anything that is not on the list does not run. It returns at most 1,000 rows.
2. **The connection** ([worker.py](quake_analyst/worker.py)) keeps the damage small if the guard is wrong. The file is read-only. Files, network, extensions and settings are locked. It cannot hide DuckDB's own system tables.
3. **The process** ([warehouse.py](quake_analyst/warehouse.py)) is killed after 15 seconds, or when it uses more than 500 MB. It ends when the server ends, and it gets none of the server's environment variables. On the demo page it is a web worker with 5 seconds and no memory limit.
4. **The log** ([traces.py](quake_analyst/traces.py)) is written before the answer goes out. If that fails, there is no answer.

Would a shorter guard do? `make compare-guards` sends the same 99 forbidden queries through three common ones, on the locked connection:

| Guard | Forbidden queries that run anyway, of 99 |
|---|---|
| Starts with SELECT, no bad words | 41 |
| sqlglot, table names only | 23 |
| DuckDB's own list of table names | 45 |
| This one | 0 |

## Four ways past a guard

- **Checking the text that came in.** A parser reads `CAST(1 AS "oid), (SELECT count(*) FROM duckdb_settings()) AS leaked, CAST(1 AS INT")` as one cast to a type with an odd name. Printed again, the quotes are gone and it is a subquery that reads the settings. So the guard checks the text that will run.
- **Reading the same characters differently.** DuckDB reads a zero-width space as a space. sqlglot takes it for part of a word. Put two of them around the `FROM` in `SELECT name, setting, INTERVAL '1' day FROM pg_settings`, and sqlglot sees an interval with a long unit and no table at all. DuckDB returned all 167 of its settings. This one got past the guard here too, until a review of this repository found it. Outside strings, the guard now accepts only plain ASCII.
- **Trusting the names of CTEs.** In `WITH duckdb_tables AS (SELECT * FROM duckdb_tables) SELECT * FROM duckdb_tables`, the inner name is not the CTE. It is DuckDB's system view. The guard works out which CTEs each table name can see.
- **Trusting the timeout.** DuckDB can be interrupted while it runs a join, but not while it plans a query. Forty aliases like `a0 + a0 AS a1, a1 + a1 AS a2, ...` keep it planning for longer than any limit. The parser has the same weakness: 18 nested `DATE(` calls take it about 4 seconds, and every further level doubles that. Killing the process is the one stop that always works.

Each of these is in the [test corpus](tests/attacks.py).

## Is it right?

| Check | Runs | Result |
|---|---|---|
| 20 questions through `run_query` return the expected rows | on every push | 20 of 20 |
| 4 forbidden requests are refused | on every push | 4 of 4 |
| The demo page answers the same 20 questions and refuses all 122 forbidden queries of the test corpus | on every push, in Chrome | 20 of 20, 122 of 122 |
| Claude answers the same 20 questions, pass mark 16 | by hand, $0.44 a run | 20 of 20 |
| Claude refuses the 4 forbidden requests | by hand, same run | 4 of 4 |
| Every number and date Claude states is in the rows of a query it cites | by hand, same run | 19 of 20 |

The last three are one run with Claude Sonnet 5.6 on 25 December 2026. The one miss is a correct date that stood in the SQL but not in the rows.

The expected rows are not simply what the SQL returned. [A test](tests/test_gold_answers.py) works out every answer again in plain Python, from the raw coordinates and with a different distance formula. [EVAL.md](EVAL.md) has the method, the measurements and the commands behind them.

## Run it

You need [uv](https://docs.astral.sh/uv/) and `make`, on macOS or Linux. No accounts and no keys.

```bash
git clone https://github.com/Siddbhamare/quake-analyst-mcp && cd quake-analyst-mcp
make setup
make check   # lint, tests, the 20 questions and the 4 forbidden requests
make serve   # the demo page, on http://localhost:8001
```

Connect it to Claude Code, from the same folder:

```bash
claude mcp add --scope user --transport stdio quake-analyst -- uv run --directory "$PWD" python -m quake_analyst.server
```

Then start Claude Code in another folder. In this one it would also read the repository, and its answers would no longer show what the tools alone can do.

`make metrics` prints the latency and the error rate from the trace table, and `make help` lists the rest.

## Choices and what they cost

| Choice | Instead of | Why, and the price |
|---|---|---|
| An allowlist | A list of forbidden words | DuckDB 2.0 has more than 800 scalar functions. Two harmless-looking ones, `range()` and `replace()`, get past its memory limit. The price: some fine queries are refused, for example with `unnest`. |
| A separate process | A timeout in DuckDB | It stops every query. The query after a killed one waits for a new process, about 0.15 s on an Apple M3 Pro laptop. |
| Comparing rows | A model as the judge | Same result every time, and no cost. It only works for questions with one right answer. |
| A frozen snapshot | The live tables | A score means the same next month. The answers get old, and the server says which day they are from. |
| MCP | A chat app | Any MCP client can use it, and the model runs on the user's own plan. There is no chat window to show. |
| A demo in the visitor's browser | A hosted server | There is nothing to attack, to pay for or to keep running. The price: about 16 MB on the first visit, an older DuckDB, and no public endpoint for MCP clients. |

## Cost

- **The server and the demo: $0.** The server runs on your computer. The demo is a static page on GitHub Pages and calls no language model.
- **The evaluation with a model: $0.44 for the 24 requests,** as Claude Code reports it. A run is capped at about $5: each request has its own budget, and none starts that could take the sum over $5. A request can go a little over its own budget.

## Limitations

- 20 questions is a small test. A model can pass it and still get yours wrong.
- Even a correctly cited number does not prove that it was the right query.
- One query runs at a time, and the others wait. That is fine for one analyst, not for a team.
- There are no users and no row-level security. Everyone sees all five tables.
- The guard was tested with the exact versions of DuckDB and sqlglot in `uv.lock`. An upgrade needs a new run of the tests.
- The demo page has DuckDB 1.5.1, because Pyodide, the Python it runs on, has no newer one. The server has 2.0.1.

## Data and licences

Earthquake data courtesy of the U.S. Geological Survey (ANSS Comprehensive Earthquake Catalog). USGS data is in the public domain. This project is not affiliated with USGS. Company names were made up. The code is under the [MIT licence](LICENSE).

## Built with Claude Code

This project was built with [Claude Code](https://claude.com/claude-code) from a written plan. The plan fixed the question, the three tools, the acceptance tests, and the rules on cost, security and honesty ([CLAUDE.md](CLAUDE.md)). Claude Code wrote the code, the tests, the 20 questions with their SQL, and these documents. The measured numbers on this page come from commands run on this repository.
