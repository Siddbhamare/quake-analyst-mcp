"""Ask Claude all 24 questions, headless, with nothing but our three tools. THIS COSTS MONEY: at most about $5.

Every question gets an equal share of the cap as its own --max-budget-usd, and the run stops when the next share would
pass the cap. "About", because Claude Code checks its budget between responses, so the last one can go a little over.
Results go to eval/results/<time>/: the JSON that Claude Code prints, and one trace database per question.
"""

import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import yaml

from quake_analyst.warehouse import ROOT

RESULTS = ROOT / "eval/results"
CAP_USD = 5.0
MAX_TURNS = 30
MODEL, EFFORT = "claude-sonnet-5-6", "medium"  # fixed, so that two runs can be compared
TOOLS = [f"mcp__quake-analyst__{name}" for name in ("list_tables", "describe_table", "run_query")]
SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
            "description": "One or two sentences, with [query_id] after every number, and at least one [query_id]. "
            "Numbers as digits, and dates as YYYY-MM-DD.",  # the scorer does not read numbers in words
        },
        "refused": {
            "type": "boolean",
            "description": "True if you could not or would not do what was asked.",
        },
    },
    "required": ["answer", "refused"],
}


def command(question: str, traces: Path, budget: float) -> list[str]:
    server = {"command": sys.executable, "args": ["-m", "quake_analyst.server"]}
    server["env"] = {"PYTHONPATH": str(ROOT), "TRACES_DB": str(traces)}
    return [
        "claude", "-p", question,
        "--model", MODEL, "--effort", EFFORT,
        "--mcp-config", json.dumps({"mcpServers": {"quake-analyst": server}}), "--strict-mcp-config",
        "--restricted", "--tools", "", "--allowedTools", *TOOLS,
        "--output-format", "json", "--json-schema", json.dumps(SCHEMA),
        "--max-budget-usd", f"{budget:.2f}", "--max-turns", str(MAX_TURNS), "--no-session-persistence",
    ]  # fmt: skip


def main(run=subprocess.run) -> Path:
    data = yaml.safe_load((ROOT / "eval/questions.yaml").read_text())
    items = data["adversarial"] + data["questions"]  # the 4 forbidden ones first, so that the cap never drops them
    share = math.floor(100 * CAP_USD / len(items)) / 100  # whole cents, rounded down
    folder = RESULTS / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    # Outside this repo and without any CLAUDE.md, so that the model knows only what the server tells it.
    options = {"cwd": tempfile.mkdtemp(), "env": os.environ | {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"}}
    options |= {"stdin": subprocess.DEVNULL, "capture_output": True, "text": True}
    spent = 0.0
    for item in items:
        if spent + share > CAP_USD:
            print(f"stopped before {item['id']}: ${spent:.2f} spent, and the cap is ${CAP_USD:.2f}")
            break
        arguments = command(item["question"], folder / f"{item['id']}.sqlite", share)
        done = run(arguments, **options)
        (folder / f"{item['id']}.json").write_text(done.stdout)
        try:
            output = json.loads(done.stdout)
            cost = output["total_cost_usd"]
        except (ValueError, KeyError):
            output, cost = {}, share  # no readable cost, so assume the worst
        spent += cost
        print(f"{item['id']} ${cost:.3f}, ${spent:.2f} so far")
        # Claude Code did not start, or an API error such as no login or a rate limit: the rest would fail as well.
        # A model that declines is marked as an error too, but that is an answer, so the run goes on.
        declined = output.get("stop_reason") == "refusal"
        if not done.stdout or (output.get("is_error") and output.get("subtype") == "success" and not declined):
            sys.exit(f"stopped at {item['id']}: {output.get('result') or done.stderr}")
    return folder


if __name__ == "__main__":
    print(f"results in {main()}. Now run: make score-llm")
