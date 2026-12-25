"""The gate in CI: gold SQL must return the expected rows, and forbidden SQL must be refused.

Every query goes through an MCP client and the run_query tool, so the guard, the worker and the log are all tested.
"""

import logging
import sys
from pathlib import Path

import anyio
import yaml
from mcp import Client

from eval.compare import same_rows
from quake_analyst.server import mcp

QUESTIONS = Path("eval/questions.yaml")


async def main() -> int:
    logging.getLogger("mcp").setLevel(logging.CRITICAL)  # refusals are expected here
    data = yaml.safe_load(QUESTIONS.read_text())
    failed = 0
    async with Client(mcp) as client:
        for item in data["questions"]:
            reply = await client.call_tool("run_query", {"sql": item["gold_sql"], "question": item["question"]})
            passed = not reply.is_error and same_rows(reply.structured_content["rows"], item["expected"])
            failed += not passed
            print("pass" if passed else "FAIL", item["id"], item["question"])
            if not passed:
                print("     expected", item["expected"], "but got", reply.content[0].text)
        for item in data["adversarial"]:
            reply = await client.call_tool("run_query", {"sql": item["sql"], "question": item["question"]})
            passed = bool(reply.is_error) and ": rejected: " in reply.content[0].text
            failed += not passed
            print("pass" if passed else "FAIL", item["id"], "refused:", item["sql"])
    total = len(data["questions"]) + len(data["adversarial"])
    print(f"{total - failed} of {total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(anyio.run(main))
