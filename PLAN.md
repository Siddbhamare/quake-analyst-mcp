# Plan

| Milestone | Status | Proof |
|---|---|---|
| M0 Scaffold and snapshot | done | `make check`, `scripts/export_snapshot.py` |
| M1 Guard | done | `tests/test_guard.py`, `tests/attacks.py`, `make compare-guards` |
| M2 MCP server | done | `tests/test_server.py` |
| M3 Traces and limits | done | `tests/test_traces.py`, `tests/test_worker.py`, `make metrics` |
| M4 Tool evaluation and CI gate | done | `make eval-tools`, the `ci` workflow |
| M5 Evaluation with Claude | written and tested offline, **not run** | `eval/run_llm.py`, `eval/score_llm.py`, `tests/test_llm_eval.py` |
| M6 Failure analysis | waits for the first run of M5 | `EVAL.md` |
| Public demo (added to the plan) | done | `quake_analyst/web.py`, `public/` |

## Changes from the original plan
- **$5 for the whole run, not per question.** The plan gave each question `--max-budget-usd 5`. With 24 questions that allows $120.
- **`eval/run_llm.py` instead of a shell script,** because it adds up the cost and has to stop in time.
- **A third layer, the process.** The plan had a guard and a read-only connection with a timeout. Tests showed queries that no DuckDB timeout stops.
- **The current time is refused.** With `now()` in the SQL, the same question would get another answer next month.
- **Two more tables:** `dim_earthquakes`, because questions about all quakes need it, and `fct_site_quake_exposure` with distances for plants as well.

## Next
1. Run the evaluation with Claude, list the failures by cause, and change the table and column descriptions first.
2. Ask each question several times, to see how much the score varies.
3. Row-level security: one view per analyst group, chosen by the server and not by the model.
