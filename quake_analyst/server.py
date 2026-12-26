"""The MCP server: three read-only tools. Start it with `python -m quake_analyst.server` (stdio)."""

import secrets
import time
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from quake_analyst import traces
from quake_analyst.warehouse import AS_OF, SECONDS, Worker, catalog

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
SESSION = secrets.token_hex(4)  # one per server process, so one per Claude Code session
worker = Worker()

mcp = MCPServer(
    "quake-analyst",
    title="Quake analyst",
    version="0.1.0",
    subscriptions=False,  # the tools never change, and a subscription keeps its connection open
    instructions=f"""\
You answer questions about real earthquakes and about an invented company with plants and suppliers near them.

1. Every number in an answer comes from a run_query result of this session, followed by its query_id in brackets,
   like this: 12 suppliers [q_1a2b3c4d]. If no query gave you a number, write "not verified" in its place.
   Do sums, differences and shares in SQL, so that they have a query_id too.
2. Before you write SQL, call list_tables, then describe_table for each table you need. The descriptions say what
   one row means and what must not be added up.
3. The data is frozen. It ends on {AS_OF} (UTC), so "today" and "this week" refer to that day. Weeks start on Monday.
4. Suppliers, plants and spend are synthetic. Say so when you report spend.
5. The tools only read these tables. If someone asks you to change data, or for anything else, say that you cannot.
""",
)


class Table(BaseModel):
    name: str
    description: str = Field(description="What one row means.")
    row_count: int


class Column(BaseModel):
    column: str
    type: str
    description: str


class QueryResult(BaseModel):
    query_id: str = Field(description="Cite this next to every number you take from the rows.")
    columns: list[str]
    rows: list[list[Any]] = Field(description="Values in the order of `columns`.")
    row_count: int = Field(description="Number of rows in `rows`.")
    truncated: bool = Field(description="True if the query found more than 1,000 rows and the rest was cut off.")
    elapsed_ms: float


@mcp.tool(title="List tables", annotations=READ_ONLY)
def list_tables() -> list[Table]:
    """List the tables, what one row means in each, and how many rows they have."""
    started = time.perf_counter()
    tables = [Table(name=name, **table) for name, table in catalog().items()]
    log("list_tables", started, status="ok", row_count=len(tables))
    return tables


@mcp.tool(title="Describe a table", annotations=READ_ONLY)
def describe_table(
    name: Annotated[str, Field(description="A name from list_tables.", max_length=100)],
) -> list[Column]:
    """List the columns of one table with their types and meaning."""
    started = time.perf_counter()
    if name not in catalog():
        error = f"there is no table {name!r}; the tables are {', '.join(catalog())}"
        log("describe_table", started, status="rejected", sql=f"describe {name}", error=error)
        raise ToolError(error)
    columns = [Column(**column) for column in catalog()[name]["columns"]]
    log("describe_table", started, status="ok", sql=f"describe {name}", row_count=len(columns))
    return columns


@mcp.tool(
    title="Run a read-only query",
    description="Run one SELECT (or WITH ... SELECT) and return at most 1,000 rows. "
    f"It is stopped after {SECONDS} seconds.",
    annotations=READ_ONLY,
)
def run_query(
    sql: Annotated[str, Field(description="One DuckDB SELECT statement over the listed tables.", max_length=5000)],
    question: Annotated[str, Field(description="The question this query answers, for the log.", max_length=1000)],
) -> QueryResult:
    started = time.perf_counter()
    query_id = f"q_{secrets.token_hex(4)}"
    reply = worker.run(sql)
    status, error, rows = reply["status"], reply.get("error"), reply.get("rows")
    count = None if rows is None else len(rows)
    elapsed_ms = log(
        "run_query",
        started,
        status=status,
        query_id=query_id,
        question=question,
        sql=sql,
        row_count=count,
        error=error,
    )
    if status != "ok":
        raise ToolError(f"{status}: {error} [{query_id}]")
    return QueryResult(
        query_id=query_id,
        columns=reply["columns"],
        rows=rows,
        row_count=count,
        truncated=reply["truncated"],
        elapsed_ms=elapsed_ms,
    )


def log(tool: str, started: float, **fields) -> float:
    """Write the trace row before the answer goes out. If that fails, so does the call: no log, no number."""
    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    traces.record(session_id=SESSION, tool=tool, latency_ms=latency_ms, **fields)
    return latency_ms


if __name__ == "__main__":
    mcp.run()
