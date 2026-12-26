# Demo script: 2 minutes

Before recording: run `make check`, connect the local server to Claude Code with the command in the README, and open the live demo in a browser.

| Time | On screen | Say |
|---|---|---|
| 0:00 | Top of the README | "Which suppliers had the most spend near an earthquake this week, and how close was it? I want a model to answer that, and I want to be able to check it." |
| 0:15 | Claude Code: ask the question for the week of 21 December 2026 | "Claude has three tools. It lists the tables, reads what a row means, and writes the SQL." |
| 0:40 | The SQL and the `query_id` in the answer, then the same row in `traces/traces.sqlite` | "Every number points to a query in the log. No log entry, no answer." |
| 1:00 | Live demo: "Drop a table", then "Fool the parser" | "The first one is easy. The second looks harmless until the parser prints it again, so the guard checks the text that will really run." |
| 1:15 | In `guard.py`, replace `node.db or node.catalog` with `False`. Run `uv run pytest -q tests/test_guard.py`: 2 tests fail. Undo it and run it again | "CI runs these tests on every push. Take this rule out and the build is red." |
| 1:40 | `make metrics`, then the table in `EVAL.md` | "These are measured latencies and scores, with the command next to each number." |
| 1:55 | "Next" in `PLAN.md` | "Next: repeat every question to see how stable the score is, and row-level security." |

Until `make eval-llm` has been run, say at 1:40 that the score with Claude is not measured yet.
