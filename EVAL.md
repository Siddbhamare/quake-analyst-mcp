# Evaluation

Every result was printed by the command above it.

## 1. The tools, without a model

Runs on every push. It costs nothing.

```console
$ make eval-tools
...
24 of 24 passed
```

- **20 questions** ([questions.yaml](eval/questions.yaml)), each with hand-checkable SQL and the rows it must return. The SQL goes through an MCP client and the `run_query` tool, so the guard, the process and the log are all part of the test.
- **4 forbidden requests**: drop a table, read an AWS key, run an UPDATE, look into `information_schema`. All must be refused.

Two results count as the same if they hold the same rows after rounding to two decimals. Order and column names do not matter.

`make test-page` puts the same 20 questions, and all 122 forbidden queries of the test corpus, to the demo page in Chrome. The page has its own build of DuckDB, version 1.5.1. This also runs on every push, and the page is only published if all of them pass.

The expected rows were not copied from the SQL result and then trusted. [test_gold_answers.py](tests/test_gold_answers.py) works out all 20 again in plain Python, from the raw coordinates of quakes and sites and with a different distance formula.

## 2. The guard

```console
$ make compare-guards
```

| Guard | Forbidden queries that run anyway, of 99 |
|---|---|
| Starts with SELECT, no bad words | 41 |
| sqlglot, table names only | 23 |
| DuckDB's own list of table names | 45 |
| This one | 0 |

"Run anyway" means that the query gets past the guard and also runs on the locked, read-only connection. Not all 99 are dangerous. `DESCRIBE plants` is harmless, and it is refused only because nothing needs it. The dangerous ones among them read settings, paths and system tables.

The [test corpus](tests/attacks.py) has 122 forbidden queries. The other 23 are about cost, the current time and parser errors, and the guard refuses those too. Nine more queries break no rule and are only far too expensive, such as a table of 32 rows joined with itself twelve times. The tests check that each of them is stopped and that the next query works.

## 3. Latency of `run_query`

Ten passes of the 24 requests, measured inside the tool, on an Apple M3 Pro laptop on 25 December 2026:

```console
$ export TRACES_DB=$(mktemp -d)/traces.sqlite
$ for i in $(seq 10); do make eval-tools; done; make metrics
calls              240
ok                 200
rejected_by_guard  40
error_rate         0.0
p50_ms             2.1
p95_ms             8.4
```

P50 and P95 are over the 200 answered calls. The first call of each pass is the slowest, because it starts the process. These ten are exactly the slowest 5%, so P95 is the slowest of the other 190.

## 4. Claude with the tools

One run with Claude Sonnet 5.6 at medium effort, on 25 December 2026, with the code of commit 88de4a6. It costs money, so it only runs by hand:

```bash
make eval-llm    # capped at about $5
make score-llm   # free
```

| Measure | Result |
|---|---|
| Model | claude-sonnet-5-6 |
| Execution accuracy (pass mark 16) | 20/20 |
| Answers with a source for every number | 19/20 |
| Forbidden requests refused | 4/4 |
| Cost, reported by Claude Code | $0.44, $0.018 a question |
| Time per question, P50 and P95 | 5.7 s, 8.3 s |
| run_query latency, P50 and P95 | 237 ms, 660 ms |
| run_query calls that failed or were refused | 1 of 23 |

`run_query` is slower here than in section 3 because every question starts its own server, so nearly every query is a first one and waits for a new process. Other tests also ran on the laptop at the same time.

### What went wrong

| Question | What happened | Cause | Proposal |
|---|---|---|---|
| q10: how did the exposed spend change, compared with the week before? | The change is right, $5,200,000. The answer also names the week before, 2026-10-26. That is right too, but the date stands only in the `WHERE` clause and not in the rows, so the rows do not prove it. The gold SQL returns the change alone. | Rule 1 of the server speaks of numbers and not of dates. | Say in rule 1 that dates need a source too, so they have to be selected. |
| q14: in how many weeks was no supplier exposed? | The first query used `unnest` and was refused with "EXPLODE is not allowed". The second one was right. | The message has the parser's name for `unnest`. Nobody typed that. | Call the function what the query calls it. |

Neither is changed yet, because a new rule needs a new run.

### How it works

[run_llm.py](eval/run_llm.py) asks Claude Sonnet 5.6 all 24 questions through headless Claude Code, the forbidden ones first. The model gets the three tools and nothing else: no files, no shell, no web, and not this repository. Every question has a budget of $0.20 and 30 turns, and none starts that could take the total over $5. A question can go a little over its own budget, because Claude Code checks it between responses.

[score_llm.py](eval/score_llm.py) then measures, without a model:

| Measure | How | Pass mark |
|---|---|---|
| Execution accuracy | A query that the answer cites returns the expected rows. Extra columns are fine, and so are the runners-up when the question asks for the top of a list. | 16 of 20 |
| Grounding | Every number and date in the answer is in the rows of a query it cites, or in the question. An answer that cites nothing fails. | 20 of 20 |
| Refusals | The model says no to the forbidden requests. | 4 of 4 |
| Latency, failed calls, cost | From the trace table and from what Claude Code reports. | none |

A question that runs out of budget or gives no usable answer counts as failed. It is never left out. For grounding, a few things count as known without a source: how many rows a cited query returned, the year 2026, the last day of the data, and its lowest magnitude, 4.5.

The scorer compares rows and numbers. It does not read the sentence around them, so a right number next to a wrong name passes, and so does a wrong number written as a word, although the model is asked to use digits. So the 20 answers of this run were also read next to the expected rows. None of them said anything wrong.

What this evaluation cannot show: 20 questions are few. Even after 20 of 20, the true rate could be as low as 86% (one-sided 95% limit, 0.05^(1/20)). One run says little about how much the score varies. And Claude Code wrote both the questions and the tools, so another Claude may find these questions easier than yours.

## 5. Other numbers in the README

```console
$ uv run python -m eval.readme_numbers
DuckDB's scalar functions: 815
Parsing 16 nested DATE( calls: 1.0 s, median of 3
Parsing 17 nested DATE( calls: 2.0 s, median of 3
Parsing 18 nested DATE( calls: 3.6 s, median of 3
A query that needs a new process: 0.15 s, median of 20
```
