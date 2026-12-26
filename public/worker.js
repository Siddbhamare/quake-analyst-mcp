// Runs the server's own guard and query code in the browser. The page ends this worker when a query takes too long.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const [python, files] = await Promise.all([
  loadPyodide({ packages: ["duckdb"], env: { TZ: "UTC" } }),
  fetch("python.zip").then((response) => response.arrayBuffer()),
]);
python.unpackArchive(files, "zip");
const answer = python.runPython(`
import json
from quake_analyst.warehouse import SNAPSHOT
from quake_analyst.worker import answer, connect

database = connect(str(SNAPSHOT))
lambda sql: json.dumps(answer(database, sql))
`);

onmessage = ({ data }) => postMessage(answer(data));
postMessage("ready");
