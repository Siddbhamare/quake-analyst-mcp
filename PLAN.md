# Plan

| Milestone | Status | Proof |
|---|---|---|
| M0 Scaffold and snapshot | done | `make check`, `scripts/export_snapshot.py` |
| M1 Guard | done | `tests/test_guard.py`, `tests/attacks.py`, `make compare-guards` |
| M2 MCP server | done | `tests/test_server.py` |
| M3 Traces and limits | done | `tests/test_traces.py`, `tests/test_worker.py`, `make metrics` |
| M4 Tool evaluation and CI gate | done | `make eval-tools`, the `ci` workflow |
| M5 Evaluation with Claude | done, 20 of 20 | `make eval-llm`, `make score-llm`, `EVAL.md` |
| M6 Failure analysis | first run analysed, two proposals are open | `EVAL.md` |
| Demo page (added to the plan) | done | `public/`, `make test-page` |

## Changes from the original plan
- **$5 for the whole run, not per question.** The plan gave each question `--max-budget-usd 5`. With 24 questions that allows $120.
- **`eval/run_llm.py` instead of a shell script,** because it adds up the cost and has to stop in time.
- **A third layer, the process.** The plan had a guard and a read-only connection with a timeout. Tests showed queries that no DuckDB timeout stops.
- **The current time is refused.** With `now()` in the SQL, the same question would get another answer next month.
- **A demo page.** The plan only had a recorded video. The page runs the guard in the visitor's browser, so there is no server that costs money or can be attacked.
- **Two more tables:** `dim_earthquakes`, because questions about all quakes need it, and `fct_site_quake_exposure` with distances for plants as well.

## Next
1. Decide on the two proposals in section 4 of `EVAL.md`, then run the evaluation again.
2. Ask each question several times, to see how much the score varies.
3. Row-level security: one view per analyst group, chosen by the server and not by the model.
