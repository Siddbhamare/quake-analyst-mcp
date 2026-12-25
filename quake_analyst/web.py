"""The same server over HTTP: /mcp for MCP clients, and /api/query for the page in public/."""

import os

from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles

from quake_analyst.server import mcp
from quake_analyst.warehouse import ROOT


@mcp.custom_route("/api/query", methods=["POST"])
async def api_query(request: Request) -> JSONResponse:
    """Calls the MCP tool itself, so the page has the same guard, limits and log as a model."""
    try:
        arguments = await request.json()
    except ValueError:
        arguments = None
    if not isinstance(arguments, dict):
        return JSONResponse({"error": "Send a JSON object with sql and question."}, status_code=400)
    try:
        result = await mcp.call_tool("run_query", arguments)
    except UnexpectedToolError:  # a kind of ToolError, so it comes first
        return JSONResponse({"error": "Something went wrong on the server."}, status_code=500)
    except ToolError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse(result.structured_content)


def allowed() -> TransportSecuritySettings:
    """/mcp answers only under our own names, so that no other website can drive a visitor's local copy."""
    variables = ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL")
    hosts = [os.environ[name] for name in variables if os.environ.get(name)]
    local = ["localhost:*", "127.0.0.1:*"]
    return TransportSecuritySettings(
        allowed_hosts=hosts + local,
        allowed_origins=[f"https://{host}" for host in hosts] + [f"http://{host}" for host in local],
    )


# Stateless, because on Vercel two calls of one client can reach two different machines.
app = mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=allowed())
if (ROOT / "public").is_dir():  # on Vercel the CDN serves these files, and they are not part of the function
    app.mount("/", StaticFiles(directory=ROOT / "public", html=True))
